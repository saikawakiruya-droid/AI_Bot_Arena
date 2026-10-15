import dataclasses
import sys
import types
import unittest

import helpers  # noqa: F401  (sys.path の設定)

import battlecats_mock
import clash_mock

from arena_runner.errors import ConfigError
from arena_runner.games import ENGINE_NAMES, GameAdapter, get_game
from arena_runner.settings import Settings


class WaitBot:
    def decide(self, obs):
        return {"action": "wait"}


class ScenarioTests(unittest.TestCase):
    def test_scenario_names_from_both_mocks(self):
        self.assertEqual(get_game("battlecats", Settings()).scenario_names(), sorted(battlecats_mock.SCENARIOS))
        self.assertEqual(get_game("clash", Settings()).scenario_names(), sorted(clash_mock.SCENARIOS))

    def test_seed_replaced_and_other_values_kept(self):
        for game, mod in (("battlecats", battlecats_mock), ("clash", clash_mock)):
            with self.subTest(game=game):
                ad = get_game(game, Settings())
                orig = mod.SCENARIOS["basic"]
                before = dataclasses.asdict(orig)
                sc = ad.scenario("basic", 4242)
                self.assertEqual(sc.seed, 4242)
                got = dataclasses.asdict(sc)
                got.pop("seed")
                expect = dict(before)
                expect.pop("seed")
                self.assertEqual(got, expect)
                # 元のシナリオは変えない
                self.assertEqual(dataclasses.asdict(orig), before)
                self.assertIsNot(sc, orig)

    def test_unknown_scenario_lists_choices_in_japanese(self):
        ad = get_game("battlecats", Settings())
        with self.assertRaises(ConfigError) as cm:
            ad.scenario("nope", 1)
        msg = str(cm.exception)
        self.assertIn("nope", msg)
        self.assertIn("シナリオ", msg)
        for name in battlecats_mock.SCENARIOS:
            self.assertIn(name, msg)
        with self.assertRaises(ConfigError):
            ad.rules_fingerprint("nope")

    def test_unknown_game_lists_choices_in_japanese(self):
        with self.assertRaises(ConfigError) as cm:
            get_game("chess", Settings())
        msg = str(cm.exception)
        self.assertIn("chess", msg)
        self.assertIn("ゲーム", msg)
        self.assertIn("battlecats", msg)
        self.assertIn("clash", msg)

    def test_run_plays_a_match(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                ad = get_game(game, Settings())
                res = ad.run((WaitBot(), WaitBot()), ad.scenario("short", 7))
                self.assertEqual(res.summary["game"], game)
                self.assertEqual(res.summary["seed"], 7)
                self.assertEqual(res.summary["ticks"], 20)


class FingerprintTests(unittest.TestCase):
    def test_stable_for_same_scenario(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                a = get_game(game, Settings()).rules_fingerprint("basic")
                b = get_game(game, Settings()).rules_fingerprint("basic")
                self.assertEqual(a, b)
                self.assertEqual(len(a), 16)
                int(a, 16)

    def test_differs_between_scenarios(self):
        ad = get_game("battlecats", Settings())
        self.assertNotEqual(ad.rules_fingerprint("basic"), ad.rules_fingerprint("short"))
        ad = get_game("clash", Settings())
        self.assertNotEqual(ad.rules_fingerprint("basic"), ad.rules_fingerprint("wide"))

    def test_differs_between_games(self):
        self.assertNotEqual(get_game("battlecats", Settings()).rules_fingerprint("basic"),
                            get_game("clash", Settings()).rules_fingerprint("basic"))


class PublicApiOnlyTests(unittest.TestCase):
    """窓口はエンジンの公開名(run_match・Scenario・SCENARIOS・catalog)だけを使う。"""

    def _install(self, name, **attrs):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules[name] = mod
        self.addCleanup(sys.modules.pop, name, None)
        return mod

    def test_engine_names(self):
        self.assertEqual(set(ENGINE_NAMES), {"run_match", "Scenario", "SCENARIOS", "catalog"})

    def test_module_with_only_public_names_is_usable_via_settings(self):
        calls = []

        def run_match(bots, scenario):
            calls.append((bots, scenario))
            return "result"

        self._install("fake_real_engine", run_match=run_match, Scenario=battlecats_mock.Scenario,
                      SCENARIOS={"arena": battlecats_mock.Scenario("arena", seed=5)},
                      catalog=lambda name: {"rule": name})
        settings = Settings(engine_modules={"battlecats": "fake_real_engine"})
        ad = get_game("battlecats", settings)
        self.assertEqual(ad.scenario_names(), ["arena"])
        sc = ad.scenario("arena", 9)
        self.assertEqual(sc.seed, 9)
        bots = (WaitBot(), WaitBot())
        self.assertEqual(ad.run(bots, sc), "result")
        self.assertEqual(calls, [(bots, sc)])
        self.assertEqual(len(ad.rules_fingerprint("arena")), 16)

    def test_module_missing_public_name_is_config_error(self):
        self._install("broken_engine", run_match=lambda b, s: None, SCENARIOS={})
        with self.assertRaises(ConfigError) as cm:
            get_game("battlecats", Settings(engine_modules={"battlecats": "broken_engine"}))
        msg = str(cm.exception)
        self.assertIn("broken_engine", msg)
        self.assertIn("catalog", msg)

    def test_missing_module_is_config_error(self):
        with self.assertRaises(ConfigError) as cm:
            get_game("battlecats", Settings(engine_modules={"battlecats": "no_such_engine_xyz"}))
        self.assertIn("no_such_engine_xyz", str(cm.exception))

    def test_adapter_does_not_keep_the_module(self):
        ad = GameAdapter("battlecats", "battlecats_mock")
        for value in vars(ad).values():
            self.assertNotIsInstance(value, types.ModuleType)

    def test_source_uses_no_engine_internals(self):
        import pathlib
        import re
        import arena_runner.games as g
        src = pathlib.Path(g.__file__).read_text(encoding="utf-8")
        for internal in ("MockArena", "ClashArena", "MatchResult", "STATS"):
            self.assertNotIn(internal, src)
        self.assertIsNone(re.search(r"\.engine\b", src))


if __name__ == "__main__":
    unittest.main()
