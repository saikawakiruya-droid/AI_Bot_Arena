import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, Faults, ThresholdPolicy, FixedPolicy  # noqa: E402
from battlecats_mock import run_match, SCENARIOS, Scenario, catalog  # noqa: E402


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
        # 基地HPを十分大きくし、上限到達より前に試合が終わらないようにする
        sc = Scenario("rich", seed=1, max_ticks=300, start_money=3000, base_hp=1_000_000)
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"})),
                       AgentMock(FixedPolicy({"action": "wait"}))], sc)
        self.assertTrue(any(e["reason"] == "unit_limit" for e in r.events if e["event"] == "invalid_action"))
        self.assertEqual(sum(1 for e in r.events if e["event"] == "spawn" and e["player"] == 0), 30)
        mine = [a for a in r.actions if a["player"] == 0]
        self.assertTrue(all(a["valid"] for a in mine[:30]))
        self.assertTrue(mine[30:])
        self.assertTrue(all(not a["valid"] and a["reason"] == "unit_limit" for a in mine[30:]))


# 修正前のエンジンで ThresholdPolicy 同士を戦わせたときの集計(資金上限の修正で変わらないこと)
EXPECTED_SUMMARIES = {
    "basic": {"schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 185, "seed": 1,
              "base_hp": [0, 0], "money": [20, 20], "action_count": 74, "invalid_actions": 0,
              "invalid_action_rate": 0.0, "damage_dealt": [1000, 1000]},
    "short": {"schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 20, "seed": 2,
              "base_hp": [1000, 1000], "money": [40, 40], "action_count": 8, "invalid_actions": 0,
              "invalid_action_rate": 0.0, "damage_dealt": [0, 0]},
    "decisive": {"schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 90, "seed": 3,
                 "base_hp": [0, 0], "money": [30, 30], "action_count": 36, "invalid_actions": 0,
                 "invalid_action_rate": 0.0, "damage_dealt": [120, 120]},
}


class MoneyCapTests(unittest.TestCase):
    def test_existing_scenarios_summary_unchanged(self):
        self.assertEqual(set(EXPECTED_SUMMARIES), set(SCENARIOS))
        for name, expected in EXPECTED_SUMMARIES.items():
            self.assertEqual(run_match(bots(), name).summary, expected, name)

    def test_income_never_reduces_money_above_cap(self):
        seen = []

        class Spy:
            def decide(self, obs):
                seen.append((obs["tick"], obs["money"]))
                return {"action": "wait"}
        sc = Scenario("rich", seed=1, max_ticks=30, start_money=3000)
        r = run_match([Spy(), Spy()], sc)
        self.assertTrue(seen)
        for tick, money in seen:
            self.assertGreaterEqual(money, 3000, tick)
        self.assertEqual(r.summary["money"], [3000, 3000])


class Once:
    """最初の判断だけ指定の行動、以降は待機するボット。"""
    def __init__(self, action):
        self.action = action

    def decide(self, obs):
        a, self.action = self.action, {"action": "wait"}
        return a


def first_result(action, money):
    sc = Scenario("probe", seed=1, max_ticks=1, start_money=money)
    r = run_match([Once(action), Once({"action": "wait"})], sc)
    return r.actions[0]


class CatalogTests(unittest.TestCase):
    def test_catalog_values(self):
        c = catalog("basic")
        self.assertEqual(c["game"], "battlecats")
        self.assertEqual(c["units"], {
            "swordsman": {"cost": 50, "hp": 90, "speed": 2, "base_damage": 10},
            "shield": {"cost": 100, "hp": 220, "speed": 1, "base_damage": 6},
            "archer": {"cost": 150, "hp": 65, "speed": 2, "base_damage": 12},
        })
        self.assertEqual(c["unit_limit"], 30)
        self.assertEqual(c["upgrade_income"], {"cost": 200, "step": 5, "cap": 30})
        self.assertEqual(c["money_cap"], 1000)
        self.assertEqual(c["income_every"], 5)
        self.assertEqual(c["lane_length"], 100)
        self.assertEqual(c["base_attack_every"], 5)
        self.assertEqual((c["max_ticks"], c["interval"]), (400, 5))

    def test_catalog_follows_scenario(self):
        self.assertEqual(catalog("short")["max_ticks"], 20)
        c = catalog(Scenario("x", max_ticks=77, interval=3))
        self.assertEqual((c["max_ticks"], c["interval"]), (77, 3))

    def test_costs_match_engine_judgement(self):
        c = catalog("basic")
        for unit, st in c["units"].items():
            act = {"action": "spawn", "unit": unit}
            ok = first_result(act, st["cost"])
            self.assertTrue(ok["valid"], unit)
            ng = first_result(act, st["cost"] - 1)
            self.assertEqual((ng["valid"], ng["reason"]), (False, "insufficient_money"), unit)
        cost = c["upgrade_income"]["cost"]
        self.assertTrue(first_result({"action": "upgrade_income"}, cost)["valid"])
        ng = first_result({"action": "upgrade_income"}, cost - 1)
        self.assertEqual((ng["valid"], ng["reason"]), (False, "insufficient_money"))

    def test_upgrade_income_step_matches_catalog(self):
        seen = []

        class Spy(Once):
            def decide(self, obs):
                seen.append(obs["income"])
                return super().decide(obs)
        c = catalog("basic")
        sc = Scenario("probe", seed=1, max_ticks=6, start_money=c["upgrade_income"]["cost"])
        run_match([Spy({"action": "upgrade_income"}), Once({"action": "wait"})], sc)
        self.assertEqual(seen[1] - seen[0], c["upgrade_income"]["step"])


if __name__ == "__main__":
    unittest.main()
