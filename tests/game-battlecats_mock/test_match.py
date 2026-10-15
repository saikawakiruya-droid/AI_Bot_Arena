"""段階実行の試合オブジェクト Match のテスト(にゃんこ型)。"""
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, Faults, FixedPolicy, RandomPolicy, ThresholdPolicy  # noqa: E402
from battlecats_mock import Match, SCENARIOS, Scenario, run_match  # noqa: E402

WAIT = {"action": "wait"}


def fingerprint(r):
    return hashlib.sha256(json.dumps([r.events, r.states, r.summary, r.actions], sort_keys=True).encode()).hexdigest()


def drive(m, bots):
    """Match を手で回す: 判断点ごとに両陣営の観測 → 陣営0,1 の順に適用 → 1tick 進める。"""
    while not m.finished():
        if m.at_decision_point():
            obs = [m.observe(0), m.observe(1)]
            for p in (0, 1):
                m.open_decision(p)
                try:
                    action = bots[p].decide(obs[p])
                except Exception as e:
                    m.record_bot_error(p, e)
                    action = WAIT
                m.apply(p, action)
        m.advance()
    return m.finish()


def bot_pairs():
    yield "threshold", lambda: [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())]
    yield "random", lambda: [AgentMock(RandomPolicy("battlecats", 1)), AgentMock(RandomPolicy("battlecats", 2))]
    yield "faults", lambda: [
        AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}),
                  Faults(timeout_ticks={0, 5}, error_ticks={10}, invalid_ticks={15}, garbage_ticks={20})),
        AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"}))]


def strip_cause(events):
    return [{k: val for k, val in e.items() if k != "cause"} for e in events]


class MatchStepTests(unittest.TestCase):
    def test_manual_drive_equals_run_match(self):
        for label, make in bot_pairs():
            for name in SCENARIOS:
                expected = run_match(make(), name)
                got = drive(Match(name), make())
                self.assertEqual(fingerprint(got), fingerprint(expected), (label, name))
                self.assertIsNone(got.stopped_by)

    def test_accepts_scenario_object(self):
        sc = Scenario("x", seed=5, max_ticks=30)
        m = Match(sc)
        self.assertIs(m.scenario, sc)
        self.assertEqual(m.tick, 0)
        self.assertEqual(m.events, [])

    def test_decision_points_follow_scenario_interval_only(self):
        sc = Scenario("iv", seed=1, max_ticks=20, interval=3)
        m = Match(sc)
        ticks = []
        while not m.finished():
            if m.at_decision_point():
                ticks.append(m.tick)
                m.apply(0, WAIT)
                self.assertTrue(m.at_decision_point())  # 後手がまだ
                m.apply(1, WAIT)
                self.assertFalse(m.at_decision_point())  # 両陣営適用済み
            m.advance()
        self.assertEqual(ticks, list(range(0, 20, 3)))
        self.assertFalse(m.at_decision_point())
        r = m.finish()
        self.assertEqual([a["tick"] for a in r.actions], [t for t in ticks for _ in (0, 1)])

    def test_apply_returns_action_result(self):
        m = Match(Scenario("p", seed=1, max_ticks=10))
        m.open_decision(0)
        res = m.apply(0, {"action": "spawn", "unit": "swordsman"})
        self.assertEqual((res["tick"], res["player"], res["valid"], res["reason"]), (0, 0, True, "ok"))
        self.assertEqual(res["action"], {"action": "spawn", "unit": "swordsman"})
        self.assertEqual((res["money_before"], res["money_after"], res["action_seq"]), (150, 100, 0))
        self.assertEqual([e["event"] for e in res["events"]], ["spawn"])
        m.open_decision(1)
        m.record_bot_error(1, ValueError("x" * 300))
        res = m.apply(1, WAIT)
        self.assertEqual(res["action_seq"], 1)
        self.assertEqual([e["event"] for e in res["events"]], ["bot_error"])
        self.assertEqual(res["events"][0]["error"], "ValueError: " + "x" * 200)

    def test_apply_without_open_decision_uses_events_from_apply(self):
        m = Match(Scenario("p", seed=1, max_ticks=10))
        m.apply(0, {"action": "bogus"})
        res = m.apply(1, {"action": "spawn", "unit": "swordsman"})
        self.assertEqual([e["event"] for e in res["events"]], ["spawn"])

    def test_advance_returns_tick_events_and_snapshots(self):
        sc = Scenario("adv", seed=1, max_ticks=60, base_hp=1000)
        m = Match(sc)
        seen = []
        while not m.finished():
            if m.at_decision_point():
                m.apply(0, {"action": "spawn", "unit": "swordsman"} if m.tick == 0 else WAIT)
                m.apply(1, WAIT)
            n = len(m.events)
            out = m.advance()
            self.assertEqual(out, m.events[n:])
            seen += out
        self.assertTrue(any(e["event"] == "base_hit" for e in seen))
        r = m.finish()
        self.assertEqual([s["tick"] for s in r.states], list(range(0, 61, 10)))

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
        self.assertEqual(r.summary["ticks"], 7)
        self.assertEqual(r.states[-1]["tick"], 7)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_stop_by_player_matches_run_match_shape(self):
        m = Match("basic")
        m.stop(1)
        r = m.finish()
        self.assertEqual(r.stopped_by, 1)
        self.assertEqual(r.events[-1]["stopped_by"], 1)
        self.assertNotIn("aborted", r.events[-1])

    def test_finish_is_idempotent(self):
        m = Match("short")
        r1 = drive(m, [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())])
        n_events, n_states = len(r1.events), len(r1.states)
        r2 = m.finish()
        self.assertEqual(fingerprint(r1), fingerprint(r2))
        self.assertEqual((len(m.events), len(r2.states)), (n_events, n_states))
        self.assertEqual(sum(e["event"] == "match_end" for e in m.events), 1)

    def test_apply_outside_decision_point_rejected(self):
        m = Match("short")
        m.apply(0, WAIT)
        with self.assertRaises(RuntimeError):
            m.apply(0, WAIT)  # 同じ tick・同じ陣営に2回
        m.apply(1, WAIT)
        m.advance()
        with self.assertRaises(RuntimeError):
            m.apply(0, WAIT)  # tick 1 は判断点ではない


if __name__ == "__main__":
    unittest.main()
