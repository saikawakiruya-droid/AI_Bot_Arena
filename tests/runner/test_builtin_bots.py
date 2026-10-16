import unittest

import helpers  # noqa: F401  (sys.path の設定)

import battlecats_mock
import clash_mock

from arena_runner.builtin_bots import BUILTIN, BuiltinEntry, builtin_names, get_builtin, register_builtin
from arena_runner.errors import ConfigError
from arena_runner.types import BotRef

ENGINES = {"battlecats": battlecats_mock, "clash": clash_mock}
EXPECTED = {"battlecats": {"idle", "rush", "eco", "random"}, "clash": {"idle", "turtle", "raider"}}


class Recording:
    """内側のボットの行動を記録する包み。"""

    def __init__(self, inner):
        self.inner = inner
        self.actions = []

    def decide(self, obs):
        a = self.inner.decide(obs)
        self.actions.append(a)
        return a


def play(game, bot0, bot1, scenario="basic", seed=1):
    import dataclasses
    mod = ENGINES[game]
    sc = dataclasses.replace(mod.SCENARIOS[scenario], seed=seed)
    return mod.run_match((bot0, bot1), sc)


class RegistryTests(unittest.TestCase):
    def test_expected_bots_with_fixed_versions(self):
        for game, names in EXPECTED.items():
            # 本物のクラクラ型の classic_* は test_clash_builtins.py で確かめる(ここでは既存の分が変わらないこと)
            self.assertEqual({n for n in builtin_names(game) if not n.startswith("classic_")}, names)
            for name in names:
                entry = get_builtin(game, name)
                self.assertIsInstance(entry, BuiltinEntry)
                self.assertIsInstance(entry.version, int)
                self.assertGreaterEqual(entry.version, 1)
                self.assertIs(BUILTIN[game][name], entry)

    def test_unknown_name_lists_choices_in_japanese(self):
        with self.assertRaises(ConfigError) as cm:
            get_builtin("battlecats", "nobot")
        msg = str(cm.exception)
        self.assertIn("nobot", msg)
        self.assertIn("組み込みボット", msg)
        for name in EXPECTED["battlecats"]:
            self.assertIn(name, msg)

    def test_unknown_version_lists_choices(self):
        with self.assertRaises(ConfigError) as cm:
            get_builtin("battlecats", "rush", version=99)
        msg = str(cm.exception)
        self.assertIn("builtin:rush@99", msg)
        self.assertIn("builtin:rush@1", msg)
        self.assertIs(get_builtin("battlecats", "rush", version=1), BUILTIN["battlecats"]["rush"])

    def test_unknown_game_lists_choices(self):
        with self.assertRaises(ConfigError) as cm:
            get_builtin("chess", "idle")
        msg = str(cm.exception)
        self.assertIn("chess", msg)
        self.assertIn("battlecats", msg)
        self.assertIn("clash", msg)

    def test_register_trusted_bot_at_runtime(self):
        class Nl:
            def __init__(self, seed, seat):
                self.seed, self.seat = seed, seat

            def decide(self, obs):
                return {"action": "wait"}

        self.addCleanup(BUILTIN["battlecats"].pop, "nl_rule", None)
        ref = register_builtin("battlecats", "nl_rule", 3, Nl)
        self.assertEqual(ref, BotRef("builtin", "nl_rule", 3))
        self.assertIn("nl_rule", builtin_names("battlecats"))
        bot = get_builtin("battlecats", "nl_rule", version=3).factory(5, 1)
        self.assertEqual((bot.seed, bot.seat), (5, 1))
        res = play("battlecats", bot, get_builtin("battlecats", "idle").factory(5, 0), scenario="short")
        self.assertEqual(res.summary["ticks"], 20)

    def test_register_rejects_duplicates_and_bad_values(self):
        with self.assertRaises(ConfigError):
            register_builtin("battlecats", "rush", 2, lambda s, p: None)
        with self.assertRaises(ConfigError):
            register_builtin("battlecats", "bad name", 1, lambda s, p: None)
        for bad in (0, -1, "1", True):
            with self.subTest(version=bad), self.assertRaises(ConfigError):
                register_builtin("battlecats", "x_bot", bad, lambda s, p: None)
        with self.assertRaises(ConfigError):
            register_builtin("battlecats", "x_bot", 1, "not callable")
        with self.assertRaises(ConfigError):
            register_builtin("chess", "x_bot", 1, lambda s, p: None)
        self.assertNotIn("x_bot", BUILTIN["battlecats"])


class PlayTests(unittest.TestCase):
    def test_every_bot_plays_to_the_end_in_both_seats(self):
        for game, names in EXPECTED.items():
            mod = ENGINES[game]
            for name in sorted(names):
                for seat in (0, 1):
                    with self.subTest(game=game, bot=name, seat=seat):
                        bot = Recording(get_builtin(game, name).factory(7, seat))
                        other = get_builtin(game, "idle").factory(7, 1 - seat)
                        bots = (bot, other) if seat == 0 else (other, bot)
                        res = play(game, *bots, seed=7)
                        max_ticks = mod.SCENARIOS["basic"].max_ticks
                        # 最後まで: 時間切れまで進んだか、基地が壊れて勝者が決まった
                        self.assertTrue(res.summary["ticks"] == max_ticks or res.summary["winner"] is not None)
                        self.assertTrue(any(e["event"] == "match_end" for e in res.events))
                        self.assertFalse(any(e["event"] == "bot_error" for e in res.events))
                        mine = [a for a in res.actions if a["player"] == seat]
                        self.assertEqual(len(mine), len(bot.actions))
                        if name != "idle":
                            self.assertTrue(any(a["valid"] and a["action"]["action"] != "wait" for a in mine),
                                            "待機以外の有効な行動を1回は行う")
                        if name not in ("idle", "random"):
                            self.assertFalse(any(not a["valid"] for a in mine), "決まった方針のボットは無効な行動を出さない")

    def test_rush_beats_idle(self):
        rush = get_builtin("battlecats", "rush").factory(1, 0)
        idle = get_builtin("battlecats", "idle").factory(1, 1)
        self.assertEqual(play("battlecats", rush, idle).summary["winner"], 0)

    def test_raider_damages_idle(self):
        idle = get_builtin("clash", "idle").factory(1, 0)
        raider = get_builtin("clash", "raider").factory(1, 1)
        self.assertGreater(play("clash", idle, raider).summary["damage_dealt"][1], 0)


class DeterminismTests(unittest.TestCase):
    def _seq(self, seed, seat):
        bot = Recording(get_builtin("battlecats", "random").factory(seed, seat))
        other = get_builtin("battlecats", "idle").factory(seed, 1 - seat)
        play("battlecats", *((bot, other) if seat == 0 else (other, bot)), seed=seed)
        return bot.actions

    def test_random_bot_same_seed_and_seat_same_actions(self):
        self.assertEqual(self._seq(11, 0), self._seq(11, 0))
        self.assertEqual(self._seq(11, 1), self._seq(11, 1))

    def test_random_bot_differs_by_seed_or_seat(self):
        self.assertNotEqual(self._seq(11, 0), self._seq(12, 0))
        self.assertNotEqual(self._seq(11, 0), self._seq(11, 1))

    def test_new_instance_each_call(self):
        f = get_builtin("battlecats", "random").factory
        self.assertIsNot(f(1, 0), f(1, 0))


if __name__ == "__main__":
    unittest.main()
