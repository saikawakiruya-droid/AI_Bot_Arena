import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-clash/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, Faults, ClashScriptPolicy, FixedPolicy, RandomPolicy  # noqa: E402
from clash_mock import run_match, SCENARIOS  # noqa: E402


def scripted():
    return [AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())]


class ClashMockTests(unittest.TestCase):
    def test_outputs_conform_to_contract(self):
        for name in SCENARIOS:
            r = run_match(scripted(), name)
            self.assertEqual(v.validate_replay(r.replay()), [], name)

    def test_observations_conform(self):
        seen = []

        class Spy:
            def decide(self, obs):
                seen.append(obs)
                return {"action": "wait"}
        run_match([Spy(), Spy()], "short")
        for o in seen:
            self.assertEqual(v.validate_observation(o, "clash"), [], o)

    def test_deterministic(self):
        self.assertEqual(run_match(scripted(), "basic").events, run_match(scripted(), "basic").events)

    def test_all_action_kinds_work(self):
        script = iter([  # 初期資金 200: upgrade 50 → mine 80 → train 30 → deploy
            {"action": "upgrade", "building_id": 1},
            {"action": "build", "building": "mine", "x": 2, "y": 1},
            {"action": "train", "unit": "soldier"},
            {"action": "deploy", "unit": "soldier", "x": 9, "y": 5},
        ])

        class Scripted:
            def decide(self, obs):
                return next(script, {"action": "wait"})
        r = run_match([Scripted(), AgentMock(FixedPolicy({"action": "wait"}))], "basic")
        kinds = {e["event"] for e in r.events}
        self.assertTrue({"build", "upgrade", "train", "deploy"} <= kinds, kinds)

    def test_invalid_actions(self):
        script = iter([
            {"action": "build", "building": "tower", "x": 18, "y": 1},   # 相手側 → out_of_bounds
            {"action": "build", "building": "tower", "x": 1, "y": 6},    # タウンホール位置 → occupied
            {"action": "deploy", "unit": "soldier", "x": 1, "y": 1},     # 訓練なし → no_trained_unit
            {"action": "upgrade", "building_id": 999},                   # not_found
            {"action": "build", "building": "castle", "x": 1, "y": 1},   # unknown_building
        ])

        class Scripted:
            def decide(self, obs):
                return next(script, {"action": "wait"})
        r = run_match([Scripted(), AgentMock(FixedPolicy({"action": "wait"}))], "basic")
        reasons = [e["reason"] for e in r.events if e["event"] == "invalid_action"]
        self.assertEqual(reasons, ["out_of_bounds", "occupied", "no_trained_unit", "not_found", "unknown_building"])

    def test_fault_injection(self):
        a = AgentMock(ClashScriptPolicy(), Faults(timeout_ticks={0}, error_ticks={5}))
        r = run_match([a, AgentMock(ClashScriptPolicy())], "short")
        self.assertEqual(sum(e["event"] == "bot_error" for e in r.events), 2)

    def test_random_agents_never_break_contract(self):
        r = run_match([AgentMock(RandomPolicy("clash", 1)), AgentMock(RandomPolicy("clash", 2))], "basic")
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_town_hall_destroyed_ends_match(self):
        # 先手が大量に出撃して後手のタウンホールを落とす(後手は何もしない)
        class Rusher:
            def __init__(self):
                self.n = 0

            def decide(self, obs):
                self.n += 1
                if obs["trained"] > 0:
                    return {"action": "deploy", "unit": "soldier", "x": 17, "y": 6}
                return {"action": "train", "unit": "soldier"}
        from clash_mock import Scenario
        sc = Scenario("rush", seed=1, max_ticks=600, interval=1, start_money=1000)
        r = run_match([Rusher(), AgentMock(FixedPolicy({"action": "wait"}))], sc)
        self.assertEqual(r.summary["winner"], 0)
        self.assertEqual(r.summary["destruction_pct"][1] > 0, True)


if __name__ == "__main__":
    unittest.main()
