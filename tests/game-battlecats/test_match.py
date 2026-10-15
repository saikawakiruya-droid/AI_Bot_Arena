"""段階実行の試合・対戦関数・試合結果のテスト(要件 1.1〜1.7, 4.5, 4.7, 6.6、設計 MatchModule)。

使い方と規則はモック(battlecats_mock)と同じ。モックのテストと同じ観点を本物のエンジンで確かめる。
"""
import dataclasses
import unittest

import helpers  # noqa: F401  sys.path の設定
from helpers import WAIT, drive, fingerprint

from agent_mock import AgentMock, Faults, FixedPolicy, RandomPolicy, ThresholdPolicy  # noqa: E402
from arena_interface import validate as v  # noqa: E402
import battlecats_engine  # noqa: E402
from battlecats_engine import Match, MatchResult, SCENARIOS, Scenario, catalog, run_match  # noqa: E402

SPAWN_SW = {"action": "spawn", "unit": "swordsman"}


def bot_pairs():
    yield "threshold", lambda: [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())]
    yield "random", lambda: [AgentMock(RandomPolicy("battlecats", 1)), AgentMock(RandomPolicy("battlecats", 2))]
    yield "faults", lambda: [
        AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}),
                  Faults(timeout_ticks={0, 5}, error_ticks={10}, invalid_ticks={15}, garbage_ticks={20})),
        AgentMock(FixedPolicy(SPAWN_SW))]


def strip_cause(events):
    return [{k: val for k, val in e.items() if k != "cause"} for e in events]


class PublicNamesTests(unittest.TestCase):
    def test_package_exports(self):
        for name in ("Match", "MatchResult", "Scenario", "SCENARIOS", "run_match", "catalog"):
            self.assertIn(name, battlecats_engine.__all__)
            self.assertTrue(hasattr(battlecats_engine, name))
        self.assertEqual(catalog()["game"], "battlecats")
        self.assertIsInstance(SCENARIOS["basic"], Scenario)


class MatchStepTests(unittest.TestCase):
    def test_manual_drive_equals_run_match(self):
        for label, make in bot_pairs():
            for name in SCENARIOS:
                expected = run_match(make(), name)
                got = drive(Match(name), make())
                self.assertIsInstance(got, MatchResult)
                self.assertEqual(fingerprint(got), fingerprint(expected), (label, name))
                self.assertIsNone(got.stopped_by)

    def test_accepts_scenario_object_and_rejects_unknown_name(self):
        sc = Scenario("x", seed=5, max_ticks=30)
        m = Match(sc)
        self.assertIs(m.scenario, sc)
        self.assertEqual((m.tick, m.events), (0, []))
        with self.assertRaises(ValueError):
            Match("nope")

    def test_decision_points_follow_scenario_interval_only(self):
        m = Match(Scenario("iv", seed=1, max_ticks=20, interval=3))
        ticks = []
        while not m.finished():
            if m.at_decision_point():
                ticks.append(m.tick)
                m.apply(0, WAIT)
                self.assertTrue(m.at_decision_point())  # 後手がまだ
                m.apply(1, WAIT)
                self.assertFalse(m.at_decision_point())
            m.advance()
        self.assertEqual(ticks, list(range(0, 20, 3)))
        r = m.finish()
        self.assertEqual([a["tick"] for a in r.actions], [t for t in ticks for _ in (0, 1)])
        self.assertEqual([a["player"] for a in r.actions], [0, 1] * len(ticks))

    def test_apply_returns_action_result(self):
        m = Match(Scenario("p", seed=1, max_ticks=10))
        m.open_decision(0)
        res = m.apply(0, SPAWN_SW)
        self.assertEqual(set(res), {"tick", "player", "action", "valid", "reason", "money_before", "money_after",
                                    "events", "action_seq"})
        self.assertEqual((res["tick"], res["player"], res["valid"], res["reason"]), (0, 0, True, "ok"))
        self.assertEqual(res["action"], SPAWN_SW)
        cost = catalog()["units"]["swordsman"]["cost"]
        self.assertEqual((res["money_before"], res["money_after"], res["action_seq"]), (150, 150 - cost, 0))
        self.assertEqual([e["event"] for e in res["events"]], ["spawn"])
        m.open_decision(1)
        m.record_bot_error(1, ValueError("x" * 300))
        res = m.apply(1, WAIT)
        self.assertEqual(res["action_seq"], 1)
        self.assertEqual([e["event"] for e in res["events"]], ["bot_error"])
        self.assertEqual(res["events"][0]["error"], "ValueError: " + "x" * 200)

    def test_cooldown_rejection_in_action_result(self):
        m = Match(Scenario("cd", seed=1, max_ticks=40, start_money=1000))
        m.apply(0, SPAWN_SW)
        m.apply(1, WAIT)
        for _ in range(5):
            m.advance()
        m.open_decision(0)
        res = m.apply(0, SPAWN_SW)
        self.assertEqual((res["valid"], res["reason"]), (False, "spawn_cooldown"))
        self.assertEqual(res["money_before"], res["money_after"])
        self.assertEqual(res["events"][0]["remaining"], catalog()["units"]["swordsman"]["spawn_cooldown"] - 5)

    def test_apply_without_open_decision_uses_events_from_apply(self):
        m = Match(Scenario("p", seed=1, max_ticks=10))
        m.apply(0, {"action": "bogus"})
        res = m.apply(1, SPAWN_SW)
        self.assertEqual([e["event"] for e in res["events"]], ["spawn"])

    def test_advance_returns_tick_events_and_snapshots(self):
        m = Match(Scenario("adv", seed=1, max_ticks=60))
        seen = []
        while not m.finished():
            if m.at_decision_point():
                m.apply(0, SPAWN_SW)
                m.apply(1, {"action": "spawn", "unit": "shield"})
            n = len(m.events)
            out = m.advance()
            self.assertEqual(out, m.events[n:])
            seen += out
        self.assertTrue(any(e["event"] == "hit" for e in seen))
        r = m.finish()
        self.assertEqual([s["tick"] for s in r.states], list(range(0, 61, 10)))
        self.assertEqual(m.advance(), [])

    def test_apply_outside_decision_point_rejected(self):
        m = Match("short")
        m.apply(0, WAIT)
        with self.assertRaises(RuntimeError):
            m.apply(0, WAIT)  # 同じ tick・同じ陣営に2回
        m.apply(1, WAIT)
        m.advance()
        with self.assertRaises(RuntimeError):
            m.apply(0, WAIT)  # tick 1 は判断点ではない

    def test_bot_exception_becomes_wait_and_error(self):
        r = run_match([AgentMock(FixedPolicy(SPAWN_SW), Faults(error_ticks={5})), AgentMock(FixedPolicy(WAIT))],
                      "short")
        errs = [e for e in r.events if e["event"] == "bot_error"]
        self.assertEqual([(e["tick"], e["player"]) for e in errs], [(5, 0)])
        self.assertEqual(errs[0]["error"], "RuntimeError: mock agent error")
        act = [a for a in r.actions if a["tick"] == 5 and a["player"] == 0][0]
        self.assertEqual((act["action"], act["valid"]), (WAIT, True))

    def test_end_reason_and_winner_on_natural_end(self):
        r = run_match([AgentMock(ThresholdPolicy()), AgentMock(FixedPolicy(WAIT))], "decisive")
        self.assertEqual((r.summary["end_reason"], r.summary["winner"]), ("base_destroyed", 0))
        self.assertEqual((r.events[-1]["event"], r.events[-1]["end_reason"]), ("match_end", "base_destroyed"))
        r = run_match([AgentMock(FixedPolicy(WAIT)), AgentMock(FixedPolicy(WAIT))], "short")
        self.assertEqual((r.summary["end_reason"], r.summary["winner"], r.summary["ticks"]), ("max_ticks", None, 20))


class StopTests(unittest.TestCase):
    def test_external_abort_marks_match_end(self):
        m = Match("basic")
        for _ in range(7):
            if m.at_decision_point():
                m.apply(0, WAIT)
                m.apply(1, WAIT)
            m.advance()
        self.assertFalse(m.finished())
        m.stop(None)
        self.assertTrue(m.finished())
        self.assertFalse(m.at_decision_point())
        r = m.finish()
        end = r.events[-1]
        self.assertEqual(end["event"], "match_end")
        self.assertIs(end["aborted"], True)
        self.assertNotIn("stopped_by", end)
        self.assertIsNone(r.stopped_by)
        self.assertEqual((r.summary["ticks"], r.summary["end_reason"]), (7, "aborted"))
        self.assertEqual(r.states[-1]["tick"], 7)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_stop_by_player(self):
        m = Match("basic")
        m.stop(1)
        r = m.finish()
        self.assertEqual(r.stopped_by, 1)
        self.assertEqual((r.events[-1]["stopped_by"], r.summary["end_reason"]), (1, "stopped"))
        self.assertNotIn("aborted", r.events[-1])

    def test_finish_is_idempotent(self):
        m = Match("short")
        r1 = drive(m, [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())])
        n_events, n_states = len(r1.events), len(r1.states)
        r2 = m.finish()
        self.assertIs(r1, r2)
        self.assertEqual((len(m.events), len(r2.states)), (n_events, n_states))
        self.assertEqual(sum(e["event"] == "match_end" for e in m.events), 1)

    def test_early_finish_freezes_match(self):
        m = Match("basic")
        r = m.finish()
        n = (len(r.events), len(r.states), len(r.actions))
        self.assertTrue(m.finished())
        self.assertFalse(m.at_decision_point())
        with self.assertRaises(RuntimeError):
            m.apply(0, WAIT)
        self.assertEqual(m.advance(), [])
        m.stop(0)
        self.assertEqual((m.tick, (len(r.events), len(r.states), len(r.actions))), (0, n))
        self.assertIs(m.finish(), r)


class HookBot:
    """フックをすべて持つテスト用ボット。stop_at 回目の判断で中断を求める。"""

    def __init__(self, actions, stop_at=None):
        self.actions = list(actions)
        self.stop_at = stop_at
        self.calls = []
        self.received = []
        self.decisions = 0

    def on_events(self, events):
        self.calls.append(("events", list(events)))
        self.received += events

    def decide(self, obs):
        self.decisions += 1
        self.calls.append(("decide", obs))
        return self.actions.pop(0) if self.actions else dict(WAIT)

    def stop_requested(self):
        return self.stop_at is not None and self.decisions >= self.stop_at

    def on_action_result(self, result):
        self.calls.append(("result", result))
        self.received += result["events"]


class HookTests(unittest.TestCase):
    def test_hook_order_and_action_result(self):
        h = HookBot([SPAWN_SW, {"action": "spawn", "unit": "archer"}, {"action": "upgrade_income"}])
        r = run_match([h, AgentMock(FixedPolicy(WAIT))], "short")
        kinds = [c[0] for c in h.calls]
        self.assertEqual(kinds, ["events", "decide", "result"] * (len(kinds) // 3))
        self.assertEqual(len(kinds) // 3, sum(a["player"] == 0 for a in r.actions))
        results = [c[1] for c in h.calls if c[0] == "result"]
        second = results[1]  # 資金 110 で弓兵(150) → 資金不足
        self.assertEqual((second["valid"], second["reason"]), (False, "insufficient_money"))
        self.assertEqual(second["money_before"], second["money_after"])
        for res, act in zip(results, [a for a in r.actions if a["player"] == 0]):
            self.assertEqual((res["tick"], res["action"], res["valid"], res["reason"]),
                             (act["tick"], act["action"], act["valid"], act["reason"]))

    def test_received_events_are_prefix_of_engine_events(self):
        for name in ("short", "decisive"):
            hs = [HookBot([SPAWN_SW] * 200),
                  HookBot([{"action": "spawn", "unit": "shield"}, {"action": "bogus"}] * 100)]
            r = run_match(hs, name)
            for h in hs:
                self.assertTrue(h.received)
                self.assertEqual(h.received, r.events[:len(h.received)], name)

    def test_events_hook_delivers_opponent_events_before_decide(self):
        h = HookBot([])
        run_match([AgentMock(FixedPolicy(SPAWN_SW)), h], "short")
        first = h.calls[0]
        self.assertEqual(first[0], "events")
        self.assertEqual([(e["event"], e["player"]) for e in first[1]], [("spawn", 0)])

    def test_stop_requested_ends_match(self):
        h = HookBot([SPAWN_SW] * 10, stop_at=3)
        r = run_match([h, HookBot([])], "basic")
        self.assertEqual(r.stopped_by, 0)
        self.assertEqual([a["player"] for a in r.actions], [0, 1, 0, 1])  # 3回目以降は処理されない
        self.assertEqual((r.summary["ticks"], r.summary["end_reason"]), (10, "stopped"))
        self.assertEqual((r.events[-1]["event"], r.events[-1]["stopped_by"]), ("match_end", 0))
        self.assertEqual(r.states[-1]["tick"], 10)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_bot_error_in_decide_is_delivered_to_hooks(self):
        class Raiser(HookBot):
            def decide(self, obs):
                super().decide(obs)
                if self.decisions == 2:
                    raise RuntimeError("boom")
                return SPAWN_SW
        h = Raiser([])
        r = run_match([h, HookBot([])], "short")
        result = [c[1] for c in h.calls if c[0] == "result"][1]
        self.assertEqual([e["event"] for e in result["events"]], ["bot_error"])
        self.assertEqual(h.received, r.events[:len(h.received)])


class Script:
    """tick ごとに決めた行動を返すボット(無い tick は default)。値が例外なら送出する。"""

    def __init__(self, plan, default=WAIT):
        self.plan, self.default = plan, default

    def decide(self, obs):
        a = self.plan.get(obs["tick"], self.default)
        if isinstance(a, BaseException):
            raise a
        return a


def prov_bots():
    return [Script({5: RuntimeError("boom"), 10: {"action": "bogus"}}, SPAWN_SW),
            Script({0: {"action": "upgrade_income"}, 5: {"action": "spawn", "unit": "archer"}},
                   {"action": "spawn", "unit": "shield"})]


# 基地HPは、ユニットの撃破(death)が試合の終わりより前に起きる値にする(4.2 でレーンを短くしたため 200 から上げた)
PROV_SC = Scenario("prov", seed=4, max_ticks=300, start_money=250, base_hp=300)


class ProvenanceAndReplayTests(unittest.TestCase):
    def test_off_by_default_and_stripped_output_identical(self):
        cases = [(PROV_SC, prov_bots)] + [(name, make) for _, make in bot_pairs() for name in SCENARIOS]
        for sc, make in cases:
            off, on = drive(Match(sc), make()), drive(Match(sc, provenance=True), make())
            self.assertTrue(all("cause" not in e for e in off.events))
            self.assertTrue(all("cause" in e for e in on.events))
            self.assertEqual(strip_cause(on.events), off.events)
            self.assertEqual((on.states, on.summary, on.actions), (off.states, off.summary, off.actions))

    def test_every_event_has_valid_origin(self):
        r = drive(Match(PROV_SC, provenance=True), prov_bots())
        kinds = set()
        spawned = {e["id"]: e for e in r.events if e["event"] == "spawn"}
        for e in r.events:
            kinds.add(e["event"])
            c = e["cause"]
            self.assertEqual(v.validate_cause(c), [])
            if e["event"] in ("spawn", "upgrade_income", "invalid_action", "bot_error"):
                act = r.actions[c["action_seq"]]
                self.assertEqual((act["tick"], act["player"]), (e["tick"], e["player"]), e)
            elif e["event"] in ("hit", "base_hit"):
                self.assertEqual(c, {"action_seq": spawned[e["id"]]["cause"]["action_seq"], "unit_id": e["id"]})
            elif e["event"] == "death":
                self.assertEqual(c["unit_id"], e["killer_id"])
            else:
                self.assertEqual(c, {"action_seq": None})
        self.assertTrue({"spawn", "upgrade_income", "invalid_action", "bot_error", "hit", "death",
                         "match_end"} <= kinds, kinds)

    def test_replay_passes_contract(self):
        for sc in [PROV_SC] + list(SCENARIOS):
            for prov in (False, True):
                r = drive(Match(sc, provenance=prov), prov_bots())
                lines = r.replay()
                self.assertEqual(v.validate_replay(lines), [], sc)
                self.assertEqual(lines[0]["scenario"], r.scenario.name)
                self.assertEqual(lines[-1]["end_reason"], r.summary["end_reason"])

    def test_replay_with_negative_seed(self):
        r = run_match([AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())],
                      dataclasses.replace(SCENARIOS["short"], seed=-1))
        lines = r.replay()
        self.assertEqual((lines[0]["seed"], lines[-1]["seed"]), (-1, -1))
        self.assertEqual(v.validate_replay(lines), [])


if __name__ == "__main__":
    unittest.main()
