import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, Faults, ThresholdPolicy, FixedPolicy  # noqa: E402
from battlecats_mock import run_match, SCENARIOS, Scenario  # noqa: E402


def bots():
    return [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())]


class MockEngineTests(unittest.TestCase):
    def test_outputs_conform_to_contract(self):
        for name in SCENARIOS:
            r = run_match(bots(), name)
            self.assertEqual(v.validate_replay(r.replay()), [], name)
            for e in r.events:
                self.assertEqual(v.validate_event(e), [], e)

    def test_observations_conform(self):
        seen = []

        class Spy:
            def decide(self, obs):
                seen.append(obs)
                return {"action": "wait"}
        run_match([Spy(), Spy()], "short")
        self.assertTrue(seen)
        for o in seen:
            self.assertEqual(v.validate_observation(o), [], o)

    def test_deterministic_and_seed_matters(self):
        a = run_match(bots(), "basic").events
        b = run_match(bots(), "basic").events
        self.assertEqual(a, b)
        other = run_match(bots(), Scenario("basic", seed=99, max_ticks=400)).states
        base = run_match(bots(), "basic").states
        self.assertNotEqual(other, base)  # v0.1 では seed が結果に影響しなかった

    def test_decisive_scenario_has_winner(self):
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"})),
                       AgentMock(FixedPolicy({"action": "wait"}))], "decisive")
        self.assertEqual(r.summary["winner"], 0)
        self.assertEqual(r.summary["base_hp"][1], 0)
        self.assertLess(r.summary["ticks"], 400)

    def test_invalid_actions_logged_not_fatal(self):
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}), Faults(invalid_ticks={0, 5}, garbage_ticks={10})),
                       AgentMock(FixedPolicy({"action": "wait"}))], "short")
        reasons = [e["reason"] for e in r.events if e["event"] == "invalid_action"]
        self.assertEqual(reasons.count("unknown_action"), 3)
        self.assertGreater(r.summary["invalid_action_rate"], 0)

    def test_insufficient_money_and_bot_errors(self):
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}), Faults(timeout_ticks={0, 5}, error_ticks={10})),
                       AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}))], "short")
        errs = [e for e in r.events if e["event"] == "bot_error"]
        self.assertEqual(len(errs), 3)
        self.assertTrue(any(e["event"] == "invalid_action" and e["reason"] == "insufficient_money" for e in r.events))

    def test_unit_limit(self):
        sc = Scenario("rich", seed=1, max_ticks=300, start_money=3000)
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"})),
                       AgentMock(FixedPolicy({"action": "wait"}))], sc)
        self.assertTrue(any(e["reason"] == "unit_limit" for e in r.events if e["event"] == "invalid_action"))
        self.assertEqual(sum(1 for e in r.events if e["event"] == "spawn" and e["player"] == 0), 30)


if __name__ == "__main__":
    unittest.main()
