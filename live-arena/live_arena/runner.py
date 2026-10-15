"""試合スレッド(MatchRunner): 命令とエージェントの応答を受信箱で受け、時計と速さに合わせて ArenaSession を進める。

- アクター型: 試合の状態を変えるのは試合スレッドだけ。HTTP ハンドラは submit で命令を積んで結果を待ち、
  エージェントのスレッドは応答を受信箱に積むだけ。
- 進行状態: idle / paused / running / stepping / to_decision / holding / finished。
  holding は判断点で未確定の判断がある状態(tick は進めない。一時停止・終了・介入は受け付ける)。
- 速さ: 1x = 1秒あたり5tick。待ち時間は running のときだけ入れる(stepping・to_decision・最速は待たない)。
  tick の時刻は「基準の時刻と tick」から計算し、一時停止・判断待ち・速さの変更の後は基準を取り直す
  (遅れを取り戻すための連続実行をしない)。
- リアルタイム+最速: 判断点を開く前に、前の判断点で送った依頼の応答を壁時計で最大
  MAX_SPEED_REPLY_WAIT_S 秒だけ待つ(届けばすぐ進む)。待たないと試合スレッドがエージェントの
  スレッドより先に進み、応答がすべて遅延の待機になるため。テスト用時計の時刻は進めない。
- 承認の提案が届くと自動で一時停止(理由は承認)し、選択で承認待ちが無くなれば元の再生状態に戻す。
  利用者が明示的に一時停止した場合は戻さない(4.2, 4.5)。一時停止中に届いた提案は、その後に再生を
  再開したとき(承認待ちが残っていれば)に承認待ちとして自動一時停止する。
- 試合が終わると(打ち切りを含む)一度だけ Store で保存し、保存先か失敗の理由を system ログと
  画面用の状態に載せる(9.5, 9.6)。保存先と理由の表示はプロジェクトからの相対パス(プロジェクトの外なら
  名前だけ)にし、ローカルの絶対パスを出さない。試合スレッドの予期しない例外は「内部エラー」として記録し、
  試合を打ち切って保存を試みる(サーバーは落とさない)。
- 依存の向き: runner は broker を import しない(on_new_match / on_state で渡される)。
"""
import datetime
import queue
import threading
import time
from pathlib import Path
from dataclasses import dataclass, field
from typing import Callable, Optional

from .config import DEFAULT_SPEED, ConfigError, MatchConfig, parse_match_config, tick_seconds
from .decisions import NoPendingApproval
from .games import get_live_game
from .logbook import LogBook
from .session import ArenaSession, NoReservation
from .store import display_path, save_match

RUN_STATES = ("idle", "paused", "running", "stepping", "to_decision", "holding", "finished")
_ACTIVE = ("running", "stepping", "to_decision")
PROJECT_ROOT = Path(__file__).resolve().parents[2]   # 保存先の表示の基準(リポジトリの直下)
MAX_SPEED_REPLY_WAIT_S = 0.2   # リアルタイム+最速で、1つの判断点の前に応答を待つ壁時計の上限


@dataclass(frozen=True)
class Command:
    name: str                   # start/pause/resume/step/next_decision/end/speed/mode/operator/
                                # reserve/cancel_reservation/approval/note
    args: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    error: Optional[str] = None     # 日本語
    status: int = 200               # HTTP への写像: 400 入力不正 / 409 状態の競合
    data: Optional[dict] = None     # 命令ごとの結果(note は {"note_id": n})


class _Conflict(Exception):
    """状態の競合(409)。"""


class _BadRequest(Exception):
    """入力の誤り(400)。"""


@dataclass
class _Pending:
    cmd: Command
    done: threading.Event = field(default_factory=threading.Event)
    result: Optional[CommandResult] = None


@dataclass(frozen=True)
class _Reply:
    match_id: int
    reply: object               # AgentReply


_CLOSE = object()


class MatchRunner:
    def __init__(self, clock, on_new_match: Callable[[int, LogBook], None], on_state: Callable[[dict], None],
                 out_dir, make_agents: Optional[Callable[[MatchConfig], list]] = None,
                 now_label: Optional[Callable[[], str]] = None, project_root=None):
        """on_new_match / on_state は SseBroker の attach / publish_state を渡す。

        make_agents を与えると、試合ごとに設定のエージェントの代わりに make_agents(config) の
        2体を使う(テスト用)。now_label は保存先のフォルダ名の先頭(既定は現在の日時)。
        project_root は保存先の表示の基準(既定はリポジトリの直下)。
        """
        self._clock = clock
        self._on_new_match = on_new_match
        self._on_state = on_state
        self._out_dir = out_dir
        self._project_root = project_root if project_root is not None else PROJECT_ROOT
        self._make_agents = make_agents
        self._now_label = now_label or (lambda: datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        self._inbox = queue.Queue()
        self._wake = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self.state_errors = []          # on_state が投げた例外(試合は止めない)
        # ここから下は試合スレッドだけが触る
        self._session = None
        self._match_id = 0
        self._state = "idle"
        self._holding = False
        self._pause_reason = None
        self._reply_wait = None         # (tick, 壁時計の期限): リアルタイム+最速で応答を待つ判断点
        self._resume_to = None          # 承認で自動一時停止したときの元の再生状態
        self._approval_deferred = False  # 一時停止中に提案が届き、再開時に承認待ちで止める
        self._saved = None
        self._save_error = None
        self._speed = DEFAULT_SPEED
        self._base_time = 0.0
        self._base_tick = 0
        self._dirty = False
        self._snapshot = self._idle_snapshot()

    # ---- 他のスレッドから ----

    def start(self):
        """試合スレッドを起動する。"""
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="match-runner", daemon=True)
        self._thread.start()

    def submit(self, cmd: Command, timeout: float = 5.0) -> CommandResult:
        """命令を受信箱に積み、試合スレッドが処理した結果を待つ。"""
        pending = _Pending(cmd)
        self._post(pending)
        if not pending.done.wait(timeout):
            return CommandResult(False, "試合の処理が応答しません。しばらくしてからもう一度試してください", 503)
        return pending.result

    def snapshot(self) -> dict:
        """最新の画面用の状態(試合スレッドが作ったもの。書き換えないこと)。

        承認待ちの残り時間(approvals[].remaining_s)は、作った時点ではなく読んだ時点の時計で計算し直す。
        """
        with self._lock:
            snap = self._snapshot
        approvals = snap.get("approvals")
        if not approvals or all(a is None or a.get("deadline") is None for a in approvals):
            return snap
        now = self._clock.now()
        fresh = [a if a is None or a.get("deadline") is None
                 else dict(a, remaining_s=max(0.0, a["deadline"] - now)) for a in approvals]
        return dict(snap, approvals=fresh)

    def close(self):
        """試合スレッドを止める(進行中の試合のエージェントの呼び出しも閉じる)。"""
        thread = self._thread
        if thread is not None:
            self._post(_CLOSE)
            thread.join(timeout=5.0)
            self._thread = None

    def _post(self, item):
        self._inbox.put(item)
        self._wake.set()

    # ---- 試合スレッド ----

    def _loop(self):
        while True:
            self._wake.clear()
            try:
                if not self._drain():
                    break
                timeout = self._progress()
            except Exception as e:  # 予期しない例外: 記録して打ち切り、スレッドは続ける
                self._internal_error(e)
                timeout = None
            self._publish_if_dirty()
            if timeout == 0:
                continue
            self._clock.wait(self._wake, timeout)
        if self._session is not None:
            self._session.close()

    def _drain(self):
        """受信箱を空にする。閉じる指示なら False。"""
        while True:
            try:
                item = self._inbox.get_nowait()
            except queue.Empty:
                return True
            if item is _CLOSE:
                return False
            if isinstance(item, _Pending):
                try:
                    item.result = self._handle(item.cmd)
                except Exception as e:
                    item.result = CommandResult(False, f"内部エラー: {type(e).__name__}: {e}", 500)
                    self._internal_error(e)
                finally:
                    if item.result is None:
                        item.result = CommandResult(False, "内部エラー", 500)
                    self._publish()
                    item.done.set()
            elif isinstance(item, _Reply):
                self._on_reply(item)

    def _on_reply(self, item):
        s = self._session
        if s is None or item.match_id != self._match_id or self._state == "finished":
            return   # 終わった試合への応答は捨てる
        event = s.handle_reply(item.reply, self._clock.now())
        self._dirty = True
        if event is not None:
            self._auto_pause([event])

    def _progress(self):
        """進められるだけ進める。次に待つ秒数(0 ならすぐ次へ、None なら起こされるまで)を返す。"""
        s = self._session
        if s is None or self._state not in _ACTIVE:
            return None
        if self._approval_deferred:
            self._approval_deferred = False
            if self._pending_approvals(s):
                self._auto_pause([True])
                return None
        now = self._clock.now()
        if s.finished():
            self._complete()
            return None
        if s.at_decision_point() and not s.decision_open():
            if self._wait_replies_at_max_speed(s):
                return 0
            events = s.open_decision_point(now)
            self._dirty = True
            if self._state == "to_decision":
                self._pause("decision_point")
                return None
            self._auto_pause(events)
            if self._state not in _ACTIVE:
                return None
        if s.decision_open():
            if not s.try_resolve(now):
                if not self._holding:
                    self._holding = True
                    self._dirty = True
                deadline = s.next_deadline()
                return None if deadline is None else max(0.0, deadline - now)
            self._dirty = True
            if self._holding:
                self._holding = False
                self._rebase()
            return 0
        if self._state == "running":
            dt = tick_seconds(self._speed)
            if dt is not None:
                due = self._base_time + (s.tick - self._base_tick + 1) * dt
                if now < due:
                    return due - now
        s.advance_tick()
        self._dirty = True
        if s.finished():
            self._complete()
            return None
        if self._state == "stepping":
            self._pause("step")
            return None
        return 0

    def _wait_replies_at_max_speed(self, s):
        """リアルタイム+最速の判断点の前で、応答を壁時計で少しだけ待つ。待ったら True(受信箱を処理し直す)。"""
        if not (self._state == "running" and self._speed == "max" and s.mode == "realtime"
                and s.awaiting_replies()):
            self._reply_wait = None
            return False
        if self._reply_wait is None or self._reply_wait[0] != s.tick:
            self._reply_wait = (s.tick, time.monotonic() + MAX_SPEED_REPLY_WAIT_S)
        remaining = self._reply_wait[1] - time.monotonic()
        if remaining <= 0:
            return False
        self._wake.wait(remaining)   # 応答(受信箱への投函)か命令で起きる
        return True

    def _rebase(self):
        self._base_time = self._clock.now()
        self._base_tick = self._session.tick if self._session is not None else 0

    def _pause(self, reason):
        self._state = "paused"
        self._pause_reason = reason
        self._holding = False
        self._resume_to = None
        self._dirty = True

    def _auto_pause(self, events):
        """承認の提案で自動一時停止する(4.2)。一時停止中なら止め方を変えず(利用者の一時停止を保つ)、
        再開したときに承認待ちで止まるよう覚えておく。"""
        if not events:
            return
        if self._state in _ACTIVE:
            previous = self._state
            self._pause("approval")
            self._resume_to = previous
        elif self._state == "paused" and self._pause_reason != "approval":
            self._approval_deferred = True

    def _pending_approvals(self, s):
        return any(a is not None for a in s.coordinator.approvals(self._clock.now()))

    def _complete(self):
        """試合の終了処理(打ち切りを含む)と一度だけの保存。"""
        s = self._session
        self._state = "finished"
        self._holding = False
        self._pause_reason = None
        self._resume_to = None
        self._approval_deferred = False
        self._dirty = True
        try:
            s.finish()
        except Exception as e:
            self._save_failed(s, f"試合の終了処理に失敗しました({type(e).__name__}: {e})")
            s.close()
            return
        self._save(s)

    def _save(self, s):
        try:
            paths = save_match(self._out_dir, s.export(), self._now_label())
        except OSError as e:
            self._save_failed(s, f"保存先に書き込めませんでした({self._os_error_text(e)})")
            return
        except ValueError as e:
            self._save_failed(s, f"リプレイが契約に合わないため保存しませんでした({e})")
            return
        except Exception as e:
            self._save_failed(s, f"保存中に予期しないエラーが起きました({type(e).__name__}: {e})")
            return
        folder = self._shown(paths.folder)
        self._saved = folder
        s.log.append("system", s.tick, None, f"試合ログとリプレイを保存しました: {folder}", None,
                     {"type": "saved", "folder": folder, "log": self._shown(paths.log),
                      "replay": self._shown(paths.replay)})

    def _shown(self, path):
        return display_path(path, self._project_root)

    def _os_error_text(self, e):
        """OSError の理由(ファイル名は表示用にして、ローカルの絶対パスを出さない)。"""
        if e.strerror and e.filename is not None:
            return f"{type(e).__name__}: {e.strerror}: {self._shown(e.filename)}"
        if e.strerror:
            return f"{type(e).__name__}: {e.strerror}"
        return f"{type(e).__name__}: {e}"

    def _save_failed(self, s, reason):
        self._save_error = reason
        s.log.append("system", s.tick, None, f"試合ログとリプレイを保存できませんでした: {reason}", None,
                     {"type": "save_failed", "error": reason})

    def _internal_error(self, exc):
        """予期しない例外を「内部エラー」として記録し、試合を打ち切って保存を試みる。"""
        s = self._session
        self._dirty = True
        if s is None:
            return
        reason = f"{type(exc).__name__}: {exc}"
        try:
            s.log.append("system", s.tick, None, f"内部エラー: {reason}。試合を打ち切ります", None,
                         {"type": "internal_error", "error": reason})
        except Exception:
            pass
        if self._state == "finished":
            return
        try:
            s.end()
        except Exception:
            pass
        self._complete()

    # ---- 命令 ----

    def _handle(self, cmd):
        try:
            data = self._dispatch(cmd)
            return CommandResult(True, data=data)
        except (_BadRequest, ConfigError, ValueError, TypeError) as e:
            return CommandResult(False, str(e), 400)
        except (_Conflict, NoPendingApproval, NoReservation) as e:
            return CommandResult(False, str(e), 409)
        finally:
            self._dirty = True

    def _dispatch(self, cmd):
        name, args = cmd.name, dict(cmd.args or {})
        if name == "start":
            return self._start(args)
        handler = _HANDLERS.get(name)
        if handler is None:
            raise _BadRequest(f"操作「{name}」はありません。選べる値: start, {', '.join(_HANDLERS)}")
        s = self._session
        if s is None:
            raise _Conflict("試合がありません。先に試合を開始してください")
        if self._state == "finished":
            raise _Conflict("試合は終わっています。新しい試合を開始してください")
        return handler(self, s, args)

    def _start(self, args):
        if self._state not in ("idle", "finished"):
            raise _Conflict("試合が進行中です。今の試合を終了してから新しい試合を開始してください")
        config = args.get("config")
        if isinstance(config, dict):
            config = parse_match_config(config)
        elif not isinstance(config, MatchConfig):
            raise _BadRequest("試合の設定(config)を指定してください")
        try:
            game = get_live_game(config.game, config.engine)
        except ValueError as e:
            raise _BadRequest(str(e)) from None
        match_id = self._match_id + 1
        log = LogBook()
        agents = self._make_agents(config) if self._make_agents is not None else None
        session = ArenaSession(config, game, self._clock, log,
                               lambda reply, m=match_id: self._post(_Reply(m, reply)), agents=agents)
        self._match_id, self._session = match_id, session
        self._state, self._holding, self._pause_reason = "paused", False, None
        self._resume_to, self._saved, self._save_error = None, None, None
        self._approval_deferred = False
        self._speed = config.speed
        self._rebase()
        self._on_new_match(match_id, log)
        return {"match_id": match_id}

    def _cmd_pause(self, s, args):
        if self._state == "paused" and self._pause_reason != "approval":
            raise _Conflict("すでに一時停止しています")
        self._pause("user")
        s.log_intervention("pause", {})

    def _need_paused(self, what):
        if self._state != "paused":
            raise _Conflict(f"{what}は一時停止中にだけ指示できます")

    def _cmd_resume(self, s, args):
        if self._state != "paused":
            raise _Conflict("一時停止していません")
        self._state, self._pause_reason, self._resume_to = "running", None, None
        self._rebase()
        s.log_intervention("resume", {})

    def _cmd_step(self, s, args):
        self._need_paused("コマ送り")
        self._state, self._pause_reason = "stepping", None
        s.log_intervention("step", {})

    def _cmd_next_decision(self, s, args):
        self._need_paused("「次の判断点まで」")
        self._state, self._pause_reason = "to_decision", None
        s.log_intervention("next_decision", {})

    def _cmd_end(self, s, args):
        s.end()            # 打ち切りの介入は ArenaSession が記録する
        self._complete()

    def _cmd_speed(self, s, args):
        speed = args.get("speed")
        tick_seconds(speed)    # 無ければ選べる値つきの ConfigError
        self._speed = speed
        self._rebase()         # 次の tick から新しい速さ
        s.log_intervention("speed", {"speed": speed})

    def _cmd_mode(self, s, args):
        s.set_mode(args.get("mode"))

    def _cmd_operator(self, s, args):
        s.set_operator(args.get("player"), args.get("operator"))

    def _cmd_reserve(self, s, args):
        s.reserve(args.get("player"), args.get("action"))

    def _cmd_cancel_reservation(self, s, args):
        s.cancel_reservation(args.get("player"))

    def _cmd_approval(self, s, args):
        s.approve(args.get("player"), args.get("choice"), args.get("action"), self._clock.now())
        if (self._state == "paused" and self._pause_reason == "approval" and self._resume_to is not None
                and not self._pending_approvals(s)):
            self._state, self._pause_reason, self._resume_to = self._resume_to, None, None   # 元の再生状態へ(4.5)
            self._rebase()

    def _cmd_note(self, s, args):
        return {"note_id": s.add_note(args.get("player"), args.get("text"))}

    # ---- 画面用の状態 ----

    def _run_state(self):
        if self._holding and self._state in _ACTIVE:
            return "holding"
        return self._state

    def _idle_snapshot(self):
        return {"match_id": None, "run_state": "idle", "pause_reason": None, "speed": self._speed,
                "result": None, "saved": None, "save_error": None, "last_seq": 0}

    def _publish_if_dirty(self):
        if self._dirty:
            self._publish()

    def _publish(self):
        self._dirty = False
        if self._session is None:
            snap = self._idle_snapshot()
        else:
            snap = self._session.snapshot({"match_id": self._match_id, "run_state": self._run_state(),
                                           "pause_reason": self._pause_reason, "speed": self._speed,
                                           "saved": self._saved, "save_error": self._save_error})
        with self._lock:
            self._snapshot = snap
        try:
            self._on_state(snap)
        except Exception as e:  # 配信の失敗で試合を止めない
            self.state_errors.append(f"{type(e).__name__}: {e}")


_HANDLERS = {
    "pause": MatchRunner._cmd_pause, "resume": MatchRunner._cmd_resume, "step": MatchRunner._cmd_step,
    "next_decision": MatchRunner._cmd_next_decision, "end": MatchRunner._cmd_end,
    "speed": MatchRunner._cmd_speed, "mode": MatchRunner._cmd_mode, "operator": MatchRunner._cmd_operator,
    "reserve": MatchRunner._cmd_reserve, "cancel_reservation": MatchRunner._cmd_cancel_reservation,
    "approval": MatchRunner._cmd_approval, "note": MatchRunner._cmd_note,
}
