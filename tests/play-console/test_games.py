import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console.games import GAMES, GameSpec, get_game

import battlecats_mock
import clash_mock
from agent_mock import AgentMock, ClashScriptPolicy, FixedPolicy, RandomPolicy, ThresholdPolicy
from arena_interface import validate as v


class GameRegistryTests(unittest.TestCase):
    def test_both_games_registered(self):
        self.assertEqual(set(GAMES), {"battlecats", "clash"})
        for name, g in GAMES.items():
            self.assertIsInstance(g, GameSpec)
            self.assertEqual(g.name, name)
            self.assertTrue(g.title)

    def test_engine_and_scenarios(self):
        bc, cl = GAMES["battlecats"], GAMES["clash"]
        self.assertIs(bc.run_match, battlecats_mock.run_match)
        self.assertIs(cl.run_match, clash_mock.run_match)
        self.assertIs(bc.scenarios, battlecats_mock.SCENARIOS)
        self.assertIs(cl.scenarios, clash_mock.SCENARIOS)
        self.assertEqual(bc.default_scenario, "basic")
        self.assertEqual(cl.default_scenario, "basic")
        self.assertEqual(bc.title, "にゃんこ型")
        self.assertEqual(cl.title, "クラクラ型")

    def test_policies_and_defaults(self):
        self.assertEqual(set(GAMES["battlecats"].policies), {"threshold", "random", "spawn", "wait"})
        self.assertEqual(set(GAMES["clash"].policies), {"script", "random", "wait"})
        self.assertEqual(GAMES["battlecats"].default_opponent, "threshold")
        self.assertEqual(GAMES["clash"].default_opponent, "script")

    def test_make_policy_uses_agent_mock_policies(self):
        bc, cl = GAMES["battlecats"], GAMES["clash"]
        sc = bc.make_scenario("basic", None, None)
        self.assertIsInstance(bc.make_policy("threshold", sc, 1), ThresholdPolicy)
        self.assertIsInstance(bc.make_policy("random", sc, 1), RandomPolicy)
        spawn = bc.make_policy("spawn", sc, 0)
        self.assertIsInstance(spawn, FixedPolicy)
        self.assertEqual(spawn({}), {"action": "spawn", "unit": "swordsman"})
        self.assertEqual(bc.make_policy("wait", sc, 0)({}), {"action": "wait"})
        csc = cl.make_scenario("wide", None, None)
        self.assertIsInstance(cl.make_policy("script", csc, 0), ClashScriptPolicy)
        r = cl.make_policy("random", csc, 1)
        self.assertIsInstance(r, RandomPolicy)
        self.assertEqual((r.game, r.w, r.h), ("clash", csc.width, csc.height))
        self.assertEqual(cl.make_policy("wait", csc, 0)({}), {"action": "wait"})

    def test_random_policy_seed_depends_on_scenario_seed_and_side(self):
        bc = GAMES["battlecats"]
        sc = bc.make_scenario("basic", 7, None)
        obs = {"money": 0, "income": 0, "enemy_units": []}
        seq = lambda p: [p(obs) for _ in range(20)]  # noqa: E731
        self.assertEqual(seq(bc.make_policy("random", sc, 0)), seq(RandomPolicy("battlecats", seed=7)))
        self.assertEqual(seq(bc.make_policy("random", sc, 1)), seq(RandomPolicy("battlecats", seed=8)))

    def test_policies_play_a_match(self):
        for g in GAMES.values():
            sc = g.make_scenario("short", None, None)
            for name in g.policies:
                bots = [AgentMock(g.make_policy(name, sc, 0)), AgentMock(g.make_policy(g.default_opponent, sc, 1))]
                r = g.run_match(bots, sc)
                self.assertEqual(v.validate_replay(r.replay()), [], (g.name, name))

    def test_make_scenario_overrides(self):
        for g in GAMES.values():
            base = g.scenarios["short"]
            self.assertEqual(g.make_scenario("short", None, None), base)
            sc = g.make_scenario("short", 99, 33)
            self.assertEqual((sc.name, sc.seed, sc.max_ticks), ("short", 99, 33))
            self.assertEqual(g.scenarios["short"], base)  # 元の定義は変えない
            r = g.run_match([AgentMock(g.make_policy("wait", sc, 0)), AgentMock(g.make_policy("wait", sc, 1))], sc)
            self.assertEqual(r.scenario.max_ticks, 33)
            self.assertEqual(g.catalog(sc)["max_ticks"], 33)

    def test_catalog_matches_engine(self):
        bc, cl = GAMES["battlecats"], GAMES["clash"]
        self.assertEqual(bc.catalog(bc.make_scenario("basic", None, None)), battlecats_mock.catalog("basic"))
        self.assertEqual(cl.catalog(cl.make_scenario("wide", None, None)), clash_mock.catalog("wide"))

    def test_invalid_scenario_lists_choices(self):
        for g in GAMES.values():
            with self.assertRaises(ValueError) as cm:
                g.make_scenario("nope", None, None)
            for name in g.scenarios:
                self.assertIn(name, str(cm.exception))

    def test_invalid_policy_lists_choices(self):
        for g in GAMES.values():
            sc = g.make_scenario("basic", None, None)
            with self.assertRaises(ValueError) as cm:
                g.make_policy("nope", sc, 0)
            for name in g.policies:
                self.assertIn(name, str(cm.exception))

    def test_invalid_game_lists_choices(self):
        self.assertIs(get_game("clash"), GAMES["clash"])
        with self.assertRaises(ValueError) as cm:
            get_game("chess")
        self.assertIn("battlecats", str(cm.exception))
        self.assertIn("clash", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
