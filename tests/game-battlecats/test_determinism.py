"""決定性と性能のテスト(要件 3.2, 3.3, 3.4, 11.8)。

同じシナリオ・シード・ボットなら指紋(イベント・状態・サマリー・行動)が一致し、シードだけ変えると
イベントが異なる試合があり、基本シナリオの1試合が1秒以内に終わることを確かめる。
"""
import dataclasses
import time
import unittest

import helpers  # noqa: F401  sys.path の設定
from helpers import drive, fingerprint

from agent_mock import AgentMock, FixedPolicy, RandomPolicy, ThresholdPolicy  # noqa: E402
from battlecats_engine import Match, SCENARIOS, run_match  # noqa: E402

SPAWNERS = ({"action": "spawn", "unit": "swordsman"}, {"action": "spawn", "unit": "shield"})


def pairs():
    yield "threshold", lambda: [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())]
    yield "random", lambda: [AgentMock(RandomPolicy("battlecats", 1)), AgentMock(RandomPolicy("battlecats", 2))]
    yield "spawners", lambda: [AgentMock(FixedPolicy(SPAWNERS[0])), AgentMock(FixedPolicy(SPAWNERS[1]))]


class DeterminismTests(unittest.TestCase):
    def test_same_seed_same_fingerprint(self):
        for label, make in pairs():
            for name in SCENARIOS:
                a, b = run_match(make(), name), run_match(make(), name)
                self.assertEqual(fingerprint(a), fingerprint(b), (label, name))
                c = drive(Match(name, provenance=True), make())
                d = drive(Match(name, provenance=True), make())
                self.assertEqual(fingerprint(c), fingerprint(d), (label, name))

    def test_seed_changes_events(self):
        for label, make in pairs():
            prints = {}
            for seed in range(1, 6):
                r = run_match(make(), dataclasses.replace(SCENARIOS["basic"], seed=seed))
                prints[seed] = r.events
            differing = [s for s in range(2, 6) if prints[s] != prints[1]]
            self.assertTrue(differing, label)

    def test_seed_is_recorded(self):
        for seed in (1, 42, -3):
            r = run_match([AgentMock(ThresholdPolicy())] * 2, dataclasses.replace(SCENARIOS["short"], seed=seed))
            self.assertEqual(r.summary["seed"], seed)
            self.assertEqual(r.replay()[0]["seed"], seed)

    def test_bot_latency_does_not_change_result(self):
        class Slow(AgentMock):
            def decide(self, obs):
                if obs["tick"] % 50 == 0:
                    time.sleep(0.001)
                return super().decide(obs)
        fast = run_match([AgentMock(ThresholdPolicy()), AgentMock(FixedPolicy(SPAWNERS[0]))], "decisive")
        slow = run_match([Slow(ThresholdPolicy()), AgentMock(FixedPolicy(SPAWNERS[0]))], "decisive")
        self.assertEqual(fingerprint(fast), fingerprint(slow))


class PerformanceTests(unittest.TestCase):
    def test_basic_match_within_one_second(self):
        for _, make in pairs():
            bots = make()
            t0 = time.perf_counter()
            r = run_match(bots, "basic")
            elapsed = time.perf_counter() - t0
            self.assertLess(elapsed, 1.0, (r.summary["ticks"], elapsed))

    def test_crowded_lane_within_one_second(self):
        """ユニット数が上限近くまで増える試合でも1秒以内(1tick の計算が重くならない)。"""
        sc = dataclasses.replace(SCENARIOS["basic"], start_money=100000, base_hp=10**9)
        bots = [AgentMock(FixedPolicy(SPAWNERS[1])), AgentMock(FixedPolicy(SPAWNERS[1]))]
        t0 = time.perf_counter()
        r = run_match(bots, sc)
        elapsed = time.perf_counter() - t0
        self.assertGreater(max(r.summary["units_spawned"]), 20)
        self.assertLess(elapsed, 1.0, elapsed)


if __name__ == "__main__":
    unittest.main()
