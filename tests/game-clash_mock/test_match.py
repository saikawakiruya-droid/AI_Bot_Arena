"""clash_mock.Match(段階実行の試合オブジェクト)のテスト。"""
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-clash/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, ClashScriptPolicy, RandomPolicy  # noqa: E402
from clash_mock import Match, MatchResult, Scenario, SCENARIOS, run_match  # noqa: E402


def fingerprint(r):
    return hashlib.sha256(json.dumps([r.events, r.states, r.summary, r.actions], sort_keys=True).encode()).hexdigest()


def bots(policy):
    if policy == "script":
        return [AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())]
    return [AgentMock(RandomPolicy("clash", 1)), AgentMock(RandomPolicy("clash", 2))]


def drive(m, bs):
    """フックなしのボットで Match を手で回す。"""
    while not m.finished():
        if m.at_decision_point():
            obs = [m.observe(0), m.observe(1)]
            for p in (0, 1):
                m.open_decision(p)
                try:
                    action = bs[p].decide(obs[p])
                except Exception as e:  # noqa: BLE001
                    m.record_bot_error(p, e)
                    action = {"action": "wait"}
                m.apply(p, action)
        m.advance()
    return m.finish()


class Wait:
    def decide(self, obs):
        return {"action": "wait"}


class MatchTests(unittest.TestCase):
    def test_manual_drive_equals_run_match(self):
        for policy in ("script", "random"):
            for name in SCENARIOS:
                expected = run_match(bots(policy), name)
                got = drive(Match(name), bots(policy))
                self.assertIsInstance(got, MatchResult)
                self.assertEqual(fingerprint(got), fingerprint(expected), (policy, name))
                self.assertIsNone(got.stopped_by)

    def test_accepts_scenario_object(self):
        sc = Scenario("probe", max_ticks=7)
        m = Match(sc)
        self.assertIs(m.scenario, sc)
        self.assertEqual(m.tick, 0)
        r = drive(m, [Wait(), Wait()])
        self.assertEqual(r.summary["ticks"], 7)

    def test_decision_points_follow_scenario_interval(self):
        for interval in (1, 3, 5):
            m = Match(Scenario("probe", max_ticks=20, interval=interval))
            ticks = []
            while not m.finished():
                if m.at_decision_point():
                    ticks.append(m.tick)
                    m.apply(0, {"action": "wait"})
                    self.assertTrue(m.at_decision_point())  # 陣営1 がまだ
                    m.apply(1, {"action": "wait"})
                    self.assertFalse(m.at_decision_point())  # 同じ tick では判断済み
                m.advance()
            self.assertEqual(ticks, list(range(0, 20, interval)), interval)
            self.assertFalse(m.at_decision_point())

    def test_apply_returns_action_result(self):
        m = Match("short")
        m.open_decision(0)
        res = m.apply(0, {"action": "train", "unit": "soldier"})
        self.assertEqual((res["tick"], res["player"], res["valid"], res["reason"], res["action_seq"]),
                         (0, 0, True, "ok", 0))
        self.assertEqual((res["money_before"], res["money_after"]), (200, 170))
        self.assertEqual([e["event"] for e in res["events"]], ["train"])
        m.open_decision(1)
        m.record_bot_error(1, ValueError("x" * 300))
        res = m.apply(1, {"action": "wait"})
        self.assertEqual(res["action_seq"], 1)
        self.assertEqual([e["event"] for e in res["events"]], ["bot_error"])
        self.assertEqual(res["events"][0]["error"], "ValueError: " + "x" * 200)
        # open_decision なしなら apply 直前からのイベント
        m2 = Match("short")
        res = m2.apply(0, {"action": "bogus"})
        self.assertEqual([e["event"] for e in res["events"]], ["invalid_action"])
        self.assertEqual(res["action_seq"], 0)

    def test_advance_returns_tick_events_and_snapshots(self):
        m = Match(Scenario("probe", max_ticks=30, state_interval=10))
        m.apply(0, {"action": "train", "unit": "soldier"})
        m.apply(1, {"action": "wait"})
        n = len(m.events)
        for _ in range(10):
            got = m.advance()
            self.assertEqual(got, m.events[n:])
            n = len(m.events)
        self.assertEqual(m.tick, 10)
        r = m.finish()
        self.assertEqual([s["tick"] for s in r.states], [0, 10])

    def test_external_stop(self):
        m = Match("basic")
        for _ in range(3):
            m.advance()
        m.stop(None)
        self.assertTrue(m.finished())
        self.assertFalse(m.at_decision_point())
        r = m.finish()
        self.assertIsNone(r.stopped_by)
        end = r.events[-1]
        self.assertEqual(end["event"], "match_end")
        self.assertTrue(end["aborted"])
        self.assertNotIn("stopped_by", end)
        self.assertEqual(r.summary["ticks"], 3)
        self.assertEqual(r.states[-1]["tick"], 3)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_stop_by_player(self):
        m = Match("basic")
        m.stop(1)
        r = m.finish()
        self.assertEqual(r.stopped_by, 1)
        self.assertEqual(r.events[-1]["stopped_by"], 1)
        self.assertNotIn("aborted", r.events[-1])

    def test_finish_is_idempotent(self):
        m = Match("short")
        r1 = drive(m, [Wait(), Wait()])
        n = len(m.events)
        r2 = m.finish()
        self.assertEqual(len(m.events), n)
        self.assertEqual(fingerprint(r1), fingerprint(r2))
        self.assertEqual(sum(e["event"] == "match_end" for e in r2.events), 1)


if __name__ == "__main__":
    unittest.main()
