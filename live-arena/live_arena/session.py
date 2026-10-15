"""1試合の判断・適用・記録・介入を束ねる同期的な部品(ArenaSession)。試合スレッドからだけ呼ぶ。

- 判断点を開くと両陣営の観測を先に作り、DecisionCoordinator で判断を開く。
- 確定した判断は陣営0,1 の順にエンジンへ渡す(open_decision → 例外なら record_bot_error → apply。
  run_match と同じ順)。有効/無効・理由・行動番号を判断の記録に埋め、判断の記録と由来つきの
  イベントをその場でログへ書く(7.1)。後の tick のイベントは由来の行動番号から元の判断に結ぶ。
- 介入(操作者・判断モード・予約・取り消し・承認・指示メモ・終了)はすべてログに残す(7.6)。
- ゲームのルールは持たない。行動の有効・無効と勝敗はエンジンの結果だけを使う(12.1)。
"""
import dataclasses
from dataclasses import dataclass
from typing import Callable, Optional

from arena_interface.validate import validate_action

from .agents import AgentWorker, make_agent
from .causality import CausalityIndex
from .config import MODES, OPERATORS, MatchConfig
from .decisions import DecisionCoordinator, NoPendingInput, SideRuntime
from .texts import (
    action_text, cause_text, decision_text, event_text, intervention_text, render_spectator_board,
    result_text, side_name, spectator_legend, status_lines)

NOTE_MAX_CHARS = 1000


@dataclass(frozen=True)
class MatchExport:
    """保存用の試合の中身(設定・ログ・試合結果)。"""
    config: MatchConfig
    entries: list
    result: object               # エンジンの MatchResult
    aborted: bool


class NoReservation(Exception):
    """取り消す予約が無い(HTTP 409 に写す)。日本語の理由を持つ。"""


class ArenaSession:
    def __init__(self, config, game, clock, log, post: Callable[[object], None], agents=None):
        """Match(scenario, provenance=True) と陣営ごとの AgentWorker を作る。

        post はエージェントの応答(AgentReply)の投函口(本番は試合スレッドの受信箱)。
        agents を与えると設定のエージェントの代わりに使う(テスト用)。
        """
        self.config, self.game, self.clock, self.log = config, game, clock, log
        spec = game.spec
        self.scenario = spec.make_scenario(config.scenario, config.seed, config.max_ticks)
        self.catalog = spec.catalog(self.scenario)
        self.match = game.match_factory(self.scenario, True)
        self.causality = CausalityIndex()
        sides = []
        for p in (0, 1):
            side_cfg = config.sides[p]
            agent = agents[p] if agents is not None else make_agent(side_cfg.agent, game, self.scenario, p)
            sides.append(SideRuntime(player=p, operator=side_cfg.operator,
                                     worker=AgentWorker(p, agent, clock, post)))
        self.sides = sides
        self.coordinator = DecisionCoordinator(spec.name, sides, config.mode, config.approval, log)
        self.mode = config.mode
        self.speed = config.speed
        self._observations = None      # 開いている判断点の両陣営の観測
        self._reserved = set()         # 予約で決まった判断の ID
        self._errors = {}              # request_id -> エージェントの例外(bot_error の文字列を run_match と揃える)
        self._cursor = 0               # ログへ書いたエンジンのイベントの数
        self._next_note = 1
        self._result = None
        self._aborted = False
        self.log.append("system", self.tick, None,
                        f"試合開始: {spec.title} シナリオ {self.scenario.name} シード {self.scenario.seed}",
                        None, {"type": "match_start", "config": config.to_dict(),
                               "seed": self.scenario.seed, "max_ticks": self.scenario.max_ticks})

    # ---- 状態 ----

    @property
    def name(self):
        return self.game.spec.name

    @property
    def tick(self):
        return self.match.tick

    def at_decision_point(self):
        return self.match.at_decision_point()

    def decision_open(self):
        return self._observations is not None

    def finished(self):
        return self.match.finished()

    # ---- 判断点 ----

    def open_decision_point(self, now):
        """両陣営の観測を作り判断を開く。自動一時停止の要求(ApprovalEvent)のリストを返す。"""
        if self.decision_open():
            raise RuntimeError("判断点はすでに開いています")
        if not self.match.at_decision_point():
            raise RuntimeError(f"tick {self.tick} は判断点ではありません")
        observations = [self.match.observe(0), self.match.observe(1)]
        self._observations = observations
        had_reservation = {s.player for s in self.sides if s.reservation is not None}
        events = self.coordinator.open(self.tick, observations, now)
        for side in self.sides:
            if side.player in had_reservation and side.reservation is None:
                self._reserved.add(f"t{self.tick}p{side.player}")
        return events

    def try_resolve(self, now):
        """承認の期限切れを処理し、全陣営が確定していれば陣営0,1 の順に適用して True を返す。"""
        if not self.decision_open():
            return False
        self.coordinator.on_tick(now)
        if not self.coordinator.resolved():
            return False
        observations = self._observations
        for rec in self.coordinator.take():
            p = rec.player
            self.match.open_decision(p)
            if rec.decided_by == "error_wait":
                error = self._errors.pop(f"t{rec.obs_tick}p{p}", None) or RuntimeError(rec.error or "")
                self.match.record_bot_error(p, error)
            result = self.match.apply(p, rec.action)
            rec.valid, rec.reason, rec.action_seq = result["valid"], result["reason"], result["action_seq"]
            self.causality.register(rec.action_seq, rec.decision_id)
            data = dataclasses.asdict(rec)
            data["reserved"] = rec.decision_id in self._reserved
            text = decision_text(self.name, rec, observations[p], self.catalog, result["money_before"])
            self.log.append("decision", rec.exec_tick, p, text, rec.decision_id, data)
            self._flush_events(rec.decision_id, observations)
        self._observations = None
        return True

    def next_deadline(self):
        return self.coordinator.next_deadline()

    def awaiting_replies(self):
        """エージェントへの依頼のうち、次の判断点で使える応答をまだ待っているものがあれば True。"""
        return self.coordinator.awaiting_replies()

    def advance_tick(self):
        """1tick 進め、その tick のイベントを由来つきでログへ書く。"""
        self.match.advance()
        self._flush_events(None, None)

    def _flush_events(self, current_decision_id, state_hint):
        events = self.match.events
        for ev in events[self._cursor:]:
            did = self.causality.attribute(ev, current_decision_id)
            text = f"{event_text(self.name, ev, state_hint)}({cause_text(ev, did)})"
            self.log.append("event", ev.get("tick", self.tick), ev.get("player"), text, did, {"event": ev})
        self._cursor = len(events)

    # ---- 終了 ----

    def end(self):
        """試合を打ち切る(2.7)。"""
        if self.finished():
            return
        self.log_intervention("end", {})
        self.match.stop(None)
        self._aborted = True

    def finish(self):
        """冪等。エンジンの終了処理をし、match_end と結果をログへ書いて MatchResult を返す。"""
        if self._result is not None:
            return self._result
        result = self.match.finish()
        self._result = result
        self._flush_events(None, None)
        self.log.append("system", self.tick, None, result_text(self.name, result.summary, self._aborted), None,
                        {"type": "match_end", "summary": result.summary, "aborted": self._aborted})
        self.close()
        return result

    def close(self):
        for side in self.sides:
            side.worker.close()

    def export(self):
        if self._result is None:
            raise RuntimeError("試合がまだ終わっていません")
        return MatchExport(config=self.config, entries=self.log.entries(), result=self._result,
                           aborted=self._aborted)

    # ---- 介入 ----

    def log_intervention(self, kind, data, player=None):
        """介入をログに残す(MatchRunner の速度・一時停止なども、ここを通して記録する)。"""
        data = dict(data, type=kind)
        if player is not None:
            data["player"] = player
        self.log.append("intervention", self.tick, data.get("player"), intervention_text(kind, data, self.name),
                        None, data)

    def handle_reply(self, reply, now):
        if reply.error is not None:
            self._errors[reply.request_id] = reply.error
        return self.coordinator.on_agent_reply(reply, now)

    def set_operator(self, player, operator):
        if operator not in OPERATORS:
            raise ValueError(f"操作者「{operator}」はありません。選べる値: {', '.join(OPERATORS)}")
        self._check_player(player)
        self.coordinator.set_operator(player, operator)
        self.log_intervention("operator", {"operator": operator}, player)

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError(f"判断モード「{mode}」はありません。選べる値: {', '.join(MODES)}")
        self.coordinator.set_mode(mode)
        self.mode = mode
        self.log_intervention("mode", {"mode": mode})

    def reserve(self, player, action):
        """予約する。その陣営が人間の入力を待っていれば即座にその入力として使う。"""
        self._check_player(player)
        errs = validate_action(action, self.name)
        if errs:
            raise ValueError(f"行動の形式が正しくありません: {'; '.join(errs)}")
        action = dict(action)
        self.log_intervention("reserve", {"action": action}, player)
        try:
            self.coordinator.on_human_action(player, action, self.clock.now())
            self._reserved.add(f"t{self.tick}p{player}")
        except NoPendingInput:
            self.sides[player].reservation = action

    def cancel_reservation(self, player):
        self._check_player(player)
        if self.sides[player].reservation is None:
            raise NoReservation(f"{side_name(player)}に取り消す予約がありません")
        self.sides[player].reservation = None
        self.log_intervention("cancel_reservation", {}, player)

    def approve(self, player, choice, action, now):
        """承認・差し替え・待機への変更。承認待ちが無ければ NoPendingApproval。"""
        self._check_player(player)
        self.coordinator.on_approval(player, choice, action, now)
        self.log_intervention("approval", {"choice": choice, "action": action}, player)

    def add_note(self, player, text):
        """陣営あての指示メモ。メモ ID を返す。空・1000 文字超は ValueError。"""
        self._check_player(player)
        if not isinstance(text, str) or not text.strip():
            raise ValueError("指示メモが空です")
        if len(text) > NOTE_MAX_CHARS:
            raise ValueError(f"指示メモは {NOTE_MAX_CHARS} 文字以内にしてください")
        note_id = self._next_note
        self._next_note += 1
        self.sides[player].pending_notes.append({"note_id": note_id, "tick": self.tick, "text": text})
        self.log_intervention("note", {"note_id": note_id, "text": text}, player)
        return note_id

    def _check_player(self, player):
        if player not in (0, 1):
            raise ValueError(f"陣営「{player}」はありません。選べる値: 0(先手), 1(後手)")

    # ---- 画面用 ----

    def snapshot(self, run_info: Optional[dict] = None):
        """画面用の状態(盤面・状態・予約・承認待ち・待っている相手)。run_info で再生状態・速さを上書きする。"""
        run_info = dict(run_info or {})
        obs = self._observations or [self.match.observe(0), self.match.observe(1)]
        approvals = []
        now = self.clock.now()
        for a in self.coordinator.approvals(now):
            if a is None:
                approvals.append(None)
                continue
            # deadline は承認期限の時計の時刻(期限なしは None)。読む側が remaining_s を計算し直せるように載せる
            deadline = None if a["remaining_s"] is None else now + a["remaining_s"]
            approvals.append(dict(a, proposal_text=action_text(self.name, a["proposal"]), deadline=deadline))
        info = {"run_state": run_info.get("run_state", "paused"), "speed": run_info.get("speed", self.speed),
                "mode": self.mode, "tick": self.tick, "max_ticks": self.scenario.max_ticks}
        result = None
        if self._result is not None:
            result = {"summary": self._result.summary, "aborted": self._aborted,
                      "text": result_text(self.name, self._result.summary, self._aborted)}
        snap = {
            "game": self.name, "title": self.game.spec.title, "scenario": self.scenario.name,
            "seed": self.scenario.seed, "tick": self.tick, "max_ticks": self.scenario.max_ticks,
            "interval": self.scenario.interval, "speed": info["speed"], "mode": self.mode,
            "run_state": info["run_state"],
            "operators": [s.operator for s in self.sides],
            "waiting_for": self.coordinator.waiting_for(),
            "board": render_spectator_board(self.name, obs[0], self.catalog),
            "legend": spectator_legend(self.name),
            "status_lines": status_lines(self.name, obs, self.catalog, info),
            "observations": obs, "catalog": self.catalog,
            "reservations": [None if s.reservation is None else dict(s.reservation) for s in self.sides],
            "approvals": approvals, "result": result, "last_seq": self.log.last_seq(),
        }
        snap.update(run_info)   # 再生状態・試合番号・保存先など MatchRunner が持つ項目
        return snap
