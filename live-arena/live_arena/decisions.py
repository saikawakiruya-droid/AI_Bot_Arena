"""判断の確定手続き(DecisionCoordinator): 判断点ごとに陣営1つにつき1つの行動を確定する。

- 状態を変える入力はすべて試合スレッドから呼び、現在時刻を引数で受け取る(時計に依存しない)。
- 予約は操作者によらず最優先(その判断点で1回だけ消費、decided_by="human")。
- 同期: 各陣営の判断が確定するまで未確定(エージェントの応答・人間の入力を待つ)。
- リアルタイム: 判断点 D_k で送った観測への応答は D_{k+1} で実行する。間に合わなければ late_wait、
  遅れた応答は実行せずに遅延とともにログに残して捨てる。送信は陣営ごとに同時に1件まで。
- エージェントの例外は error_wait(日本語の理由つき)。
- 操作者の変更は未確定の判断から、判断モードの変更は次の判断点から適用する。
- 未配達の指示メモは、その陣営のエージェントに次に渡す観測に operator_notes として付け、
  その観測への応答を実行した判断の notes_delivered に残す。
"""
import json
import socket
import urllib.error
from dataclasses import dataclass, field
from typing import Literal, Optional

from arena_interface.http_client import AgentHttpError
from arena_interface.validate import validate_action

from .texts import side_name

DecidedBy = Literal["agent", "human", "approved", "replaced", "changed_to_wait",
                    "timeout_executed", "timeout_wait", "late_wait", "error_wait", "no_input_wait"]
HUMAN_INVOLVED = {"human", "approved", "replaced", "changed_to_wait"}
TicketState = Literal["waiting_agent", "waiting_human", "waiting_approval", "ready"]
WAIT = {"action": "wait"}
_WHAT = {"waiting_agent": "agent", "waiting_human": "human", "waiting_approval": "approval"}
AGENT_OPERATORS = ("agent", "agent_approval")


@dataclass
class DecisionRecord:
    decision_id: str                 # "t{exec_tick}p{player}"(試合内で一意)
    player: int
    operator: str
    mode: str
    obs_tick: int                    # 判断の対象の観測の tick(リアルタイムでは前の判断点)
    exec_tick: int
    proposal: object                 # エージェントの提案(無ければ None)
    action: object                   # 最終的に実行する行動(待機を含む。形式不正もそのまま)
    decided_by: str
    human_involved: bool
    latency_ms: Optional[int]
    error: Optional[str]
    notes_delivered: list
    valid: Optional[bool] = None     # 適用後にエンジンの結果で埋める
    reason: Optional[str] = None
    action_seq: Optional[int] = None


@dataclass
class SideRuntime:
    player: int
    operator: str
    worker: object                   # AgentWorker(submit を持つもの)
    reservation: Optional[dict] = None
    pending_notes: list = field(default_factory=list)   # {"note_id", "tick", "text"}


@dataclass(frozen=True)
class ApprovalEvent:
    """自動一時停止の要求(MatchRunner が paused/approval にする)。"""
    player: int
    decision_id: str


class NoPendingApproval(Exception):
    """承認待ちの提案が無い(HTTP 409 に写す)。日本語の理由を持つ。"""


class NoPendingInput(Exception):
    """人間の入力を待っている判断が無い。日本語の理由を持つ。"""


@dataclass
class _Request:
    """エージェントへの依頼(観測)。"""
    request_id: str
    obs_tick: int
    notes: list
    mode: str
    late: bool = False


@dataclass
class _Ticket:
    decision_id: str
    player: int
    operator: str
    mode: str
    tick: int
    state: str
    request_id: Optional[str] = None     # 同期: 応答を待っている依頼
    record: Optional[DecisionRecord] = None


def error_text(error):
    """エージェントの失敗の日本語の理由。"""
    detail = f"({type(error).__name__}: {str(error)[:200]})"
    if isinstance(error, AgentHttpError):
        return f"エージェントが HTTP {error.code} を返しました{detail}"
    if isinstance(error, (TimeoutError, socket.timeout)):
        return f"エージェントの応答が期限内に届きませんでした(タイムアウト){detail}"
    if isinstance(error, json.JSONDecodeError):
        return f"エージェントの応答を解釈できませんでした(形式の壊れた応答){detail}"
    if isinstance(error, (urllib.error.URLError, ConnectionError)):
        return f"エージェントと通信できませんでした{detail}"
    return f"エージェントでエラーが起きました{detail}"


class DecisionCoordinator:
    def __init__(self, game, sides, mode, approval, log):
        self.game, self.sides, self.mode, self.approval, self.log = game, list(sides), mode, approval, log
        self._tickets = {}               # player -> _Ticket(開いている判断点)
        self._outstanding = {s.player: {} for s in self.sides}   # player -> {request_id: _Request}
        self._ready = {s.player: None for s in self.sides}       # リアルタイム: 間に合った応答 (req, reply)
        self._tick = 0
        self._observations = {}

    # ---- 判断点を開く ----

    def open(self, tick, observations, now):
        """各陣営の判断を開く。開いた判断を take する前に呼ぶと RuntimeError。"""
        if self._tickets:
            raise RuntimeError("前の判断点の判断をまだ取り出していません")
        self._tick = tick
        self._observations = {s.player: observations[s.player] for s in self.sides}
        mode = self.mode
        events = []
        for side in self.sides:
            p = side.player
            t = _Ticket(decision_id=f"t{tick}p{p}", player=p, operator=side.operator, mode=mode,
                        tick=tick, state="waiting_agent")
            self._tickets[p] = t
            if mode == "sync":
                self._open_sync(side, t, observations[p], now)
            else:
                self._open_realtime(side, t, observations[p], now, events)
        return events

    def _open_sync(self, side, t, observation, now):
        self._ready[side.player] = None
        if self._use_reservation(side, t):
            return
        if side.operator == "human":
            t.state = "waiting_human"
            return
        t.request_id = self._send(side, t.decision_id, t.tick, observation)
        t.state = "waiting_agent"

    def _open_realtime(self, side, t, observation, now, events):
        p = side.player
        outstanding = self._outstanding[p]
        for req in outstanding.values():   # 前の判断点までの依頼は、ここで期限切れ
            req.late = True
        ready, self._ready[p] = self._ready[p], None
        if not self._use_reservation(side, t):
            if side.operator == "human":
                self._finish(t, WAIT, "no_input_wait")
            elif ready is not None:
                self._from_reply(t, *ready)
            else:
                late = next(iter(outstanding.values()), None)
                self._finish(t, WAIT, "late_wait", obs_tick=late.obs_tick if late else t.tick)
        if side.operator in AGENT_OPERATORS and not outstanding:
            self._send(side, t.decision_id, t.tick, observation)

    def _use_reservation(self, side, t):
        if side.reservation is None:
            return False
        action, side.reservation = side.reservation, None
        self._finish(t, action, "human")
        return True

    # ---- エージェント ----

    def _observation_for(self, side, observation):
        if not side.pending_notes:
            return observation, []
        notes, side.pending_notes = side.pending_notes, []
        sent = dict(observation)
        sent["operator_notes"] = list(observation.get("operator_notes") or []) + [
            {"tick": n["tick"], "text": n["text"]} for n in notes]
        return sent, [n["note_id"] for n in notes]

    def _send(self, side, request_id, obs_tick, observation):
        sent, note_ids = self._observation_for(side, observation)
        self._outstanding[side.player][request_id] = _Request(request_id=request_id, obs_tick=obs_tick,
                                                              notes=note_ids, mode=self.mode)
        self._log_agent(side.player, request_id, f"{side_name(side.player)}のエージェントに tick {obs_tick} の観測を送信"
                        + (f"(指示メモ {len(note_ids)} 件つき)" if note_ids else ""),
                        {"type": "request", "obs_tick": obs_tick, "notes": note_ids})
        side.worker.submit(request_id, sent)
        return request_id

    def on_agent_reply(self, reply, now):
        """エージェントの応答を受け取る。期待していない応答は「遅れた応答」として記録して捨てる。"""
        p = reply.player
        req = self._outstanding[p].pop(reply.request_id, None)
        t = self._tickets.get(p)
        if req is not None and t is not None and t.state == "waiting_agent" and t.request_id == reply.request_id:
            self._log_reply(reply)
            return self._from_reply(t, req, reply)
        if req is not None and req.mode == "realtime" and not req.late:
            self._log_reply(reply)
            self._ready[p] = (req, reply)
            return None
        self._log_agent(p, reply.request_id,
                        f"{side_name(p)}のエージェントの応答が間に合わず破棄(tick "
                        f"{req.obs_tick if req else '?'} の観測、遅延 {reply.latency_ms}ms)",
                        {"type": "late_reply", "latency_ms": reply.latency_ms})
        return None

    def _from_reply(self, t, req, reply):
        if reply.error is not None:
            self._finish(t, WAIT, "error_wait", obs_tick=req.obs_tick, latency=reply.latency_ms,
                         error=error_text(reply.error), notes=req.notes)
            return None
        self._finish(t, reply.action, "agent", proposal=reply.action, obs_tick=req.obs_tick,
                     latency=reply.latency_ms, notes=req.notes)
        return None

    def _log_reply(self, reply):
        p = reply.player
        if reply.error is not None:
            self._log_agent(p, reply.request_id,
                            f"{side_name(p)}のエージェントが失敗({reply.latency_ms}ms): {error_text(reply.error)}",
                            {"type": "error", "latency_ms": reply.latency_ms, "error": error_text(reply.error)})
        else:
            self._log_agent(p, reply.request_id, f"{side_name(p)}のエージェントが応答({reply.latency_ms}ms)",
                            {"type": "reply", "latency_ms": reply.latency_ms})

    def _log_agent(self, player, request_id, text, data):
        self.log.append("agent", self._tick, player, text, request_id, dict(data, request_id=request_id))

    # ---- 人間 ----

    def on_human_action(self, player, action, now):
        """人間の入力待ちを解消する。待っていなければ NoPendingInput、形式不正なら ValueError。"""
        t = self._tickets.get(player)
        if t is None or t.state != "waiting_human":
            raise NoPendingInput(f"{side_name(player)}は人間の入力を待っていません")
        errs = validate_action(action, self.game)
        if errs:
            raise ValueError(f"行動の形式が正しくありません: {'; '.join(errs)}")
        self._finish(t, action, "human")

    # ---- 変更 ----

    def set_operator(self, player, operator):
        """操作者を変える。未確定の判断にはすぐ適用する(確定済みの判断は変えない)。"""
        side = self._side(player)
        side.operator = operator
        t = self._tickets.get(player)
        if t is None or t.state == "ready":
            return
        t.operator = operator
        if operator == "human":
            t.request_id = None
            if t.mode == "sync":
                t.state = "waiting_human"
            else:
                self._finish(t, WAIT, "no_input_wait")
        elif t.state == "waiting_human":
            t.request_id = self._send(side, t.decision_id, t.tick, self._observations[t.player])
            t.state = "waiting_agent"

    def set_mode(self, mode):
        """判断モードを変える。次の判断点から使う。"""
        self.mode = mode

    # ---- 取り出し ----

    def resolved(self):
        return bool(self._tickets) and all(t.state == "ready" for t in self._tickets.values())

    def take(self):
        """確定した判断を陣営0,1 の順に返し、判断点を閉じる。未確定なら RuntimeError。"""
        if not self.resolved():
            raise RuntimeError("まだ確定していない判断があります")
        records = [self._tickets[p].record for p in sorted(self._tickets)]
        self._tickets = {}
        return records

    def waiting_for(self):
        """画面表示用: 未確定の判断が何を待っているか [{"player", "what"}]。"""
        return [{"player": p, "what": _WHAT[t.state]} for p, t in sorted(self._tickets.items())
                if t.state != "ready"]

    # ---- 内部 ----

    def _side(self, player):
        for s in self.sides:
            if s.player == player:
                return s
        raise ValueError(f"陣営 {player} はありません")

    def _finish(self, t, action, decided_by, proposal=None, obs_tick=None, latency=None, error=None, notes=()):
        t.record = DecisionRecord(
            decision_id=t.decision_id, player=t.player, operator=t.operator, mode=t.mode,
            obs_tick=t.tick if obs_tick is None else obs_tick, exec_tick=t.tick, proposal=proposal,
            action=dict(action) if isinstance(action, dict) else action, decided_by=decided_by,
            human_involved=decided_by in HUMAN_INVOLVED, latency_ms=latency, error=error,
            notes_delivered=list(notes))
        t.state = "ready"
        t.request_id = None
