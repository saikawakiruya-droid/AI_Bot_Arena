import json
import unittest

import helpers  # noqa: F401  (sys.path の設定)
import live_arena  # noqa: F401
import battlecats_mock
import clash_mock
from play_console.games import GAMES
from live_arena.config import DEFAULT_SPEED, MODES, OPERATORS, SPEEDS
from live_arena.games import LIVE_GAMES, LiveGame, get_live_game, list_options


class GetLiveGameTests(unittest.TestCase):
    def test_both_games_registered_with_play_console_spec(self):
        self.assertEqual(list(LIVE_GAMES), ["battlecats", "clash"])
        for name in ("battlecats", "clash"):
            lg = get_live_game(name)
            self.assertIsInstance(lg, LiveGame)
            self.assertIs(lg.spec, GAMES[name])

    def test_match_factory_builds_engine_match_with_provenance(self):
        engines = {"battlecats": battlecats_mock.Match, "clash": clash_mock.Match}
        for name, cls in engines.items():
            lg = get_live_game(name)
            sc = lg.spec.make_scenario("basic", seed=3, max_ticks=50)
            m = lg.match_factory(sc, True)
            self.assertIsInstance(m, cls)
            self.assertTrue(m.provenance)
            self.assertEqual(m.scenario.seed, 3)
            self.assertFalse(lg.match_factory(sc, False).provenance)

    def test_provenance_events_carry_cause(self):
        for name in ("battlecats", "clash"):
            lg = get_live_game(name)
            m = lg.match_factory(lg.spec.make_scenario("basic", seed=1, max_ticks=5), True)
            while not m.finished():
                if m.at_decision_point():
                    for player in (0, 1):
                        m.apply(player, {"action": "wait"})
                m.advance()
            m.finish()
            evs = m.events
            self.assertTrue(evs)
            self.assertTrue(all("cause" in e for e in evs), name)

    def test_unknown_game_is_japanese_error_with_choices(self):
        with self.assertRaises(ValueError) as cm:
            get_live_game("chess")
        msg = str(cm.exception)
        self.assertIn("ゲーム「chess」はありません", msg)
        self.assertIn("battlecats", msg)
        self.assertIn("clash", msg)


class ListOptionsTests(unittest.TestCase):
    def test_options_cover_all_choices(self):
        opts = list_options()
        self.assertEqual([g["name"] for g in opts["games"]], ["battlecats", "clash"])
        self.assertEqual([g["title"] for g in opts["games"]], ["にゃんこ型", "クラクラ型"])
        for g in opts["games"]:
            spec = GAMES[g["name"]]
            self.assertEqual(g["scenarios"], list(spec.scenarios))
            self.assertEqual(g["default_scenario"], spec.default_scenario)
            self.assertEqual(g["policies"], list(spec.policies))
            self.assertEqual(g["default_policy"], spec.default_opponent)
        self.assertEqual(opts["speeds"], list(SPEEDS))
        self.assertEqual(opts["default_speed"], DEFAULT_SPEED)
        self.assertEqual(opts["modes"], list(MODES))
        self.assertEqual(opts["operators"], list(OPERATORS))

    def test_options_are_json_serializable(self):
        json.dumps(list_options(), ensure_ascii=False)


if __name__ == "__main__":
    unittest.main()
