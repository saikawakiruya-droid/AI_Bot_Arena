"""段階実行の試合(Match)・対戦関数(run_match)・試合結果(MatchResult)(要件 1.1〜1.7, 9.2, 9.4, 11.6、設計 MatchModule)。

名前・使い方・戻り値の形・例外はモック(clash_mock)と同じ。違いは内部の Arena と、
finish が終わり方(end_reason)をサマリーと試合終了の記録に渡すことだけ。
"""
from dataclasses import dataclass, field

from arena_interface.replay import build_replay

from .arena import Arena
from .rules import Scenario, resolve_scenario


@dataclass
class MatchResult:
    scenario: Scenario
    events: list
    states: list
    summary: dict
    actions: list = field(default_factory=list)
    stopped_by: int | None = None  # 中断(投了)を求めた陣営。通常終了と外部からの打ち切りは None

    def replay(self):
        """契約のリプレイ(header → state/event → summary)。契約の検証つき。"""
        s = self.scenario
        return build_replay("clash", s.seed, self.events, self.states, self.summary,
                            {"scenario": s.name, "map": {"width": s.width, "height": s.height}})


class Match:
    """判断1回・1tickずつ進められる試合。試合ループの規則はここだけに持つ(run_match はこれを回すだけ)。

    使い方: finished() でない間、at_decision_point() なら両陣営の observe → 陣営ごとに
    open_decision → (例外なら record_bot_error)→ apply。続いて advance()。最後に finish()。
    """

    def __init__(self, scenario, provenance=False):
        self.scenario = resolve_scenario(scenario)
        self.provenance = provenance
        self._arena = Arena(self.scenario, provenance)  # 開始時の状態を記録する
        self._applied = set()      # この tick で行動を適用した陣営
        self._mark = None          # open_decision の時点の (陣営, イベント数, 資金)
        self._stopped = False
        self._stopped_by = None
        self._result = None

    @property
    def tick(self):
        return self._arena.tick

    @property
    def events(self):
        return self._arena.events

    def finished(self):
        # finish 後は返した MatchResult とリストを共有するため、以降の進行・適用を止める
        return self._stopped or self._result is not None or self._arena.finished()

    def at_decision_point(self):
        return (not self.finished() and self.tick % self.scenario.interval == 0
                and len(self._applied) < 2)

    def observe(self, player):
        return self._arena.observe(player)

    def open_decision(self, player):
        """判断の区切り。行動結果に含めるイベントと money_before の起点を記録する。"""
        self._mark = (player, len(self._arena.events), self._arena.money[player])

    def record_bot_error(self, player, error):
        # 由来はこの判断で追加される行動(stop で打ち切られた場合、その行動は存在しない)
        self._arena.log("bot_error", cause={"action_seq": len(self._arena.actions)}, player=player,
                        error=f"{type(error).__name__}: {str(error)[:200]}")

    def apply(self, player, action):
        if not self.at_decision_point() or player in self._applied:
            raise RuntimeError(f"tick {self.tick} で陣営 {player} の行動は適用できない")
        a = self._arena
        if self._mark is not None and self._mark[0] == player:
            _, n0, m0 = self._mark
        else:
            n0, m0 = len(a.events), a.money[player]
        self._mark = None
        a.act(player, action)
        self._applied.add(player)
        rec = a.actions[-1]
        return {"tick": rec["tick"], "player": player, "action": rec["action"], "valid": rec["valid"],
                "reason": rec["reason"], "money_before": m0, "money_after": a.money[player],
                "events": a.events[n0:], "action_seq": len(a.actions) - 1}

    def advance(self):
        """1tick 進める(state_interval の倍数なら状態を記録)。この tick で起きたイベントを返す。終了後は []。"""
        if self.finished():
            return []
        a = self._arena
        n = len(a.events)
        a.step()
        self._applied = set()
        self._mark = None
        return a.events[n:]

    def stop(self, player):
        """打ち切り。player は投了した陣営、None は外部からの打ち切り。"""
        if self._result is not None or self._stopped:
            return
        self._stopped = True
        self._stopped_by = player

    def finish(self):
        """冪等。最後の状態の記録(必要時)・サマリー・match_end を記録して MatchResult を返す。"""
        if self._result is not None:
            return self._result
        a = self._arena
        if not self._stopped:
            summ = a.close(a.end_reason())
        elif self._stopped_by is None:
            summ = a.close("aborted", aborted=True)
        else:
            summ = a.close("stopped", stopped_by=self._stopped_by)
        self._result = MatchResult(self.scenario, a.events, a.states, summ, a.actions, self._stopped_by)
        return self._result


def run_match(bots, scenario="basic"):
    """bots は decide(obs) を持つ2体。任意のフック(すべて省略可):
    on_events(events) -- 判断の直前に、前回の通知以降のイベントを渡す
    on_action_result(result) -- 行動の処理直後に、行動結果(tick, player, action, valid, reason,
        money_before, money_after, events, action_seq)を渡す
    stop_requested() -- decide の直後に呼ぶ。真なら行動を処理せずに試合を打ち切る(stopped_by に記録)
    各陣営が on_events と on_action_result で受け取るイベントを順に連結すると、イベント列の先頭部分に一致する。
    """
    m = Match(scenario)
    cursor = [0, 0]
    while not m.finished():
        if m.at_decision_point():
            obs = [m.observe(p) for p in (0, 1)]
            for p in (0, 1):
                bot = bots[p]
                on_events = getattr(bot, "on_events", None)
                if on_events is not None:
                    on_events(m.events[cursor[p]:])
                    cursor[p] = len(m.events)
                # decide の例外で記録される bot_error も行動結果のイベントとして渡すため、ここで区切る
                m.open_decision(p)
                try:
                    action = bot.decide(obs[p])
                except Exception as e:  # 試合を止めず待機に置き換える
                    m.record_bot_error(p, e)
                    action = {"action": "wait"}
                stop = getattr(bot, "stop_requested", None)
                if stop is not None and stop():
                    m.stop(p)
                    break
                result = m.apply(p, action)
                on_result = getattr(bot, "on_action_result", None)
                if on_result is not None:
                    on_result(result)
                    cursor[p] = len(m.events)
            if m.finished():
                break
        m.advance()
    return m.finish()
