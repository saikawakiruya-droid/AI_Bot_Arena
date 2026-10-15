"""対戦の計画の展開と上限の事前検査のテスト(5.1, 5.2, 5.3, 5.5, 7.2, 9.1)。"""
import unittest
from collections import Counter

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.conditions import ConditionSet, ConditionSplit
from arena_runner.errors import ConfigError, LimitExceededError
from arena_runner.settings import RunLimits
from arena_runner.tournament import check_plan_size, plan_comparison, plan_gauntlet, plan_round_robin
from arena_runner.types import BotRef

IDLE = BotRef("builtin", "idle", 1)
RUSH = BotRef("builtin", "rush", 1)
ECO = BotRef("builtin", "eco", 1)
RANDOM = BotRef("builtin", "random", 1)
MINE1 = BotRef("script", "mine", 1)
MINE2 = BotRef("script", "mine", 2)


class RoundRobinTest(unittest.TestCase):
    def test_all_pairs_scenarios_seeds_both_seats(self):
        plan = plan_round_robin("battlecats", [IDLE, RUSH, ECO], ["basic", "short"], [1, 2])
        self.assertEqual(len(plan), 3 * 2 * 2 * 2)
        self.assertEqual([s.index for s in plan], list(range(len(plan))))
        got = Counter((s.seats, s.scenario, s.seed) for s in plan)
        for a, b in [(IDLE, RUSH), (IDLE, ECO), (RUSH, ECO)]:
            for scen in ("basic", "short"):
                for seed in (1, 2):
                    self.assertEqual(got[((a, b), scen, seed)], 1)
                    self.assertEqual(got[((b, a), scen, seed)], 1)
        self.assertTrue(all(s.split == "free" and s.game == "battlecats" for s in plan))
        self.assertEqual(len({s.pair_key for s in plan}), len(plan))

    def test_errors(self):
        cases = [
            lambda: plan_round_robin("battlecats", [IDLE], ["basic"], [1]),
            lambda: plan_round_robin("battlecats", [IDLE, RUSH], [], [1]),
            lambda: plan_round_robin("battlecats", [IDLE, RUSH], ["basic"], []),
            lambda: plan_round_robin("battlecats", [IDLE, IDLE], ["basic"], [1]),
            lambda: plan_round_robin("battlecats", [IDLE, RUSH], ["nowhere"], [1]),
            lambda: plan_round_robin("chess", [IDLE, RUSH], ["basic"], [1]),
            lambda: plan_round_robin("battlecats", [IDLE, BotRef("builtin", "nobody", 1)], ["basic"], [1]),
            lambda: plan_round_robin("battlecats", [IDLE, RUSH], ["basic"], ["x"]),
        ]
        for i, call in enumerate(cases):
            with self.subTest(case=i), self.assertRaises(ConfigError):
                call()

    def test_unknown_scenario_lists_choices(self):
        with self.assertRaises(ConfigError) as cm:
            plan_round_robin("clash", [IDLE, BotRef("builtin", "turtle", 1)], ["nowhere"], [1])
        self.assertIn("nowhere", str(cm.exception))
        self.assertIn("basic", str(cm.exception))

    def test_unknown_builtin_lists_choices(self):
        with self.assertRaises(ConfigError) as cm:
            plan_round_robin("battlecats", [IDLE, BotRef("builtin", "nobody", 1)], ["basic"], [1])
        self.assertIn("nobody", str(cm.exception))
        self.assertIn("rush", str(cm.exception))


class GauntletTest(unittest.TestCase):
    def test_challenger_vs_each_opponent(self):
        plan = plan_gauntlet("battlecats", MINE1, [IDLE, RUSH], ["basic"], [7, 8, 9], "dev")
        self.assertEqual(len(plan), 2 * 1 * 3 * 2)
        for s in plan:
            self.assertIn(MINE1, s.seats)
            self.assertEqual(s.split, "dev")
            seat = s.seats.index(MINE1)
            opp = s.seats[1 - seat]
            self.assertEqual(s.pair_key, f"{opp}|{s.scenario}|{s.seed}|{seat}")
        self.assertEqual(Counter(s.seats.index(MINE1) for s in plan), {0: 6, 1: 6})

    def test_errors(self):
        for call in (lambda: plan_gauntlet("battlecats", MINE1, [], ["basic"], [1], "dev"),
                     lambda: plan_gauntlet("battlecats", MINE1, [IDLE], ["basic"], [1], "other"),
                     lambda: plan_gauntlet("battlecats", BotRef("robot", "x", 1), [IDLE], ["basic"], [1], "dev")):
            with self.assertRaises(ConfigError):
                call()


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        self.cs = ConditionSet(
            "battlecats-test", "battlecats",
            dev=ConditionSplit((IDLE, RUSH), ("basic", "decisive"), (101, 102)),
            holdout=ConditionSplit((RANDOM, RUSH), ("basic",), (9001, 9002, 9003)))

    def test_same_conditions_for_before_and_after(self):
        plan = plan_comparison(MINE1, MINE2, self.cs)
        dev_n = 2 * 2 * 2 * 2
        hold_n = 2 * 1 * 3 * 2
        self.assertEqual(len(plan), 2 * (dev_n + hold_n))
        self.assertEqual([s.index for s in plan], list(range(len(plan))))
        for split in ("dev", "holdout"):
            def conds(bot):
                out = set()
                for s in plan:
                    if s.split == split and bot in s.seats:
                        seat = s.seats.index(bot)
                        out.add((s.seats[1 - seat], s.scenario, s.seed, seat, s.pair_key))
                return out
            self.assertEqual(conds(MINE1), conds(MINE2))
            self.assertEqual(len(conds(MINE1)), dev_n if split == "dev" else hold_n)
        dev_keys = {s.pair_key for s in plan if s.split == "dev"}
        hold_keys = {s.pair_key for s in plan if s.split == "holdout"}
        self.assertEqual(len(dev_keys), dev_n)
        self.assertTrue(all(k.split("|")[2] in ("9001", "9002", "9003") for k in hold_keys))

    def test_same_version_is_error(self):
        with self.assertRaises(ConfigError):
            plan_comparison(MINE1, MINE1, self.cs)


class PlanSizeTest(unittest.TestCase):
    def test_within_limit(self):
        plan = plan_round_robin("battlecats", [IDLE, RUSH], ["basic"], [1, 2])
        check_plan_size(plan, RunLimits(max_matches=4))

    def test_over_limit_shows_planned_and_limit(self):
        plan = plan_round_robin("battlecats", [IDLE, RUSH, ECO], ["basic"], [1, 2])
        with self.assertRaises(LimitExceededError) as cm:
            check_plan_size(plan, RunLimits(max_matches=5))
        self.assertIn("12", str(cm.exception))
        self.assertIn("5", str(cm.exception))

    def test_invalid_limits_rejected(self):
        with self.assertRaises(ConfigError):
            check_plan_size([], RunLimits(max_matches=0))


if __name__ == "__main__":
    unittest.main()
