"""5.1: ベンチマークの設定・相手の解決・試合の計画・上限の事前検査。"""
import dataclasses
import unittest

import helpers  # noqa: F401  読み込みパスの設定
from helpers import catalog_for, obs_for

from llm_agent.bench.plan import (DEFAULT_OPPONENTS, BenchConfig, BenchConfigError, PlannedMatch, check_limits,
                                  make_scenario, plan_matches, resolve_opponent, validate_config)
from llm_agent.settings import LlmSettings


def make_cfg(**kw):
    base = {"models": ("m1", "m2"), "game": "battlecats", "scenarios": ("short",), "seeds": (1, 2),
            "opponents": ("preset:counter", "builtin:rush"), "settings": LlmSettings(model="m1")}
    base.update(kw)
    return BenchConfig(**base)


class PlanTests(unittest.TestCase):
    def test_order_is_model_scenario_seed_opponent_seat(self):
        cfg = make_cfg(scenarios=("short", "basic"))
        planned = plan_matches(cfg)
        self.assertEqual(len(planned), 2 * 2 * 2 * 2 * 2)
        expected = [(m, sc, sd, op, seat) for m in cfg.models for sc in cfg.scenarios for sd in cfg.seeds
                    for op in cfg.opponents for seat in (0, 1)]
        self.assertEqual([(p.model, p.scenario, p.seed, p.opponent, p.llm_seat) for p in planned], expected)
        self.assertEqual([p.index for p in planned], list(range(len(planned))))
        self.assertIsInstance(planned[0], PlannedMatch)

    def test_every_model_gets_same_conditions(self):
        planned = plan_matches(make_cfg(models=("a", "b", "c")))
        by_model = {}
        for p in planned:
            by_model.setdefault(p.model, []).append((p.scenario, p.seed, p.opponent, p.llm_seat))
        conds = list(by_model.values())
        self.assertEqual(len(conds), 3)
        self.assertTrue(all(c == conds[0] for c in conds))

    def test_default_opponents_per_game(self):
        self.assertEqual(DEFAULT_OPPONENTS["battlecats"], ("preset:counter",))
        self.assertEqual(DEFAULT_OPPONENTS["clash"], ("preset:balanced",))
        for game, names in DEFAULT_OPPONENTS.items():
            for name in names:
                bot = resolve_opponent(game, name, catalog_for(game), 1, 1)
                self.assertTrue(callable(getattr(bot, "decide", None)))


class OpponentTests(unittest.TestCase):
    def test_builtin_and_preset_bots_decide(self):
        for game, names in (("battlecats", ("builtin:rush", "builtin:random", "preset:rush", "preset:counter")),
                            ("clash", ("builtin:turtle", "builtin:classic_balanced", "preset:balanced"))):
            for name in names:
                bot = resolve_opponent(game, name, catalog_for(game), 3, 1)
                action = bot.decide(obs_for(game, player=1))
                self.assertIn("action", action, (game, name))

    def test_unknown_builtin_lists_choices(self):
        with self.assertRaises(BenchConfigError) as cm:
            resolve_opponent("battlecats", "builtin:nope", catalog_for("battlecats"), 1, 0)
        msg = str(cm.exception)
        self.assertIn("nope", msg)
        self.assertIn("builtin:rush", msg)

    def test_unknown_preset_lists_choices(self):
        with self.assertRaises(BenchConfigError) as cm:
            resolve_opponent("clash", "preset:nope", catalog_for("clash"), 1, 0)
        self.assertIn("preset:balanced", str(cm.exception))

    def test_missing_prefix_shows_both_formats(self):
        for bad in ("rush", "foo:rush", ""):
            with self.assertRaises(BenchConfigError) as cm:
                resolve_opponent("battlecats", bad, catalog_for("battlecats"), 1, 0)
            msg = str(cm.exception)
            self.assertIn("builtin:", msg)
            self.assertIn("preset:", msg)


class ValidateTests(unittest.TestCase):
    def assertConfigError(self, cfg, *parts):
        with self.assertRaises(BenchConfigError) as cm:
            validate_config(cfg)
        for part in parts:
            self.assertIn(part, str(cm.exception))
        return str(cm.exception)

    def test_valid_config_passes(self):
        validate_config(make_cfg())
        validate_config(make_cfg(game="clash", opponents=("preset:balanced",), scenarios=("short", "wide")))

    def test_empty_lists(self):
        self.assertConfigError(make_cfg(models=()), "モデル")
        self.assertConfigError(make_cfg(scenarios=()), "シナリオ", "short")
        self.assertConfigError(make_cfg(seeds=()), "シード")
        self.assertConfigError(make_cfg(opponents=()), "相手", "preset:counter")

    def test_bad_model_names(self):
        self.assertConfigError(make_cfg(models=("m1", "m1")), "重複", "m1")
        self.assertConfigError(make_cfg(models=("m1", " ")), "モデル")

    def test_unknown_game_lists_choices(self):
        self.assertConfigError(make_cfg(game="chess"), "chess", "battlecats", "clash")

    def test_unknown_scenario_lists_choices(self):
        self.assertConfigError(make_cfg(scenarios=("nope",)), "nope", "basic", "short", "decisive")
        self.assertConfigError(make_cfg(game="clash", opponents=("preset:balanced",), scenarios=("decisive",)),
                               "decisive", "wide")

    def test_non_integer_seed(self):
        for bad in ("1", 1.5, True, None):
            self.assertConfigError(make_cfg(seeds=(1, bad)), "シード", "整数")

    def test_unknown_opponent(self):
        self.assertConfigError(make_cfg(opponents=("builtin:nope",)), "nope", "builtin:eco")

    def test_limits_out_of_range(self):
        self.assertConfigError(make_cfg(max_ticks=0), "max_ticks", "1")
        self.assertConfigError(make_cfg(max_ticks=True), "max_ticks")
        self.assertConfigError(make_cfg(max_matches=0), "max_matches", "1")
        self.assertConfigError(make_cfg(max_seconds=0), "max_seconds")
        self.assertConfigError(make_cfg(max_seconds=-5.0), "max_seconds")

    def test_settings_must_be_llm_settings(self):
        self.assertConfigError(make_cfg(settings={"model": "m1"}), "LlmSettings")


class LimitTests(unittest.TestCase):
    def test_over_limit_reports_count_and_limit(self):
        cfg = make_cfg(max_matches=10)           # 2 * 1 * 2 * 2 * 2 = 16 試合
        planned = plan_matches(cfg)
        with self.assertRaises(BenchConfigError) as cm:
            check_limits(cfg, planned)
        self.assertIn("16", str(cm.exception))
        self.assertIn("10", str(cm.exception))

    def test_within_limit_passes(self):
        cfg = make_cfg(max_matches=16)
        check_limits(cfg, plan_matches(cfg))


class ScenarioTests(unittest.TestCase):
    def test_max_ticks_override_keeps_other_values(self):
        import battlecats_engine
        import clash_engine
        for game, engine, name in (("battlecats", battlecats_engine, "decisive"), ("clash", clash_engine, "wide")):
            base = engine.SCENARIOS[name]
            sc = make_scenario(game, name, 7, 15)
            self.assertEqual(sc.max_ticks, 15)
            self.assertEqual(sc.seed, 7)
            self.assertEqual(dataclasses.replace(sc, max_ticks=base.max_ticks, seed=base.seed), base)
            self.assertEqual(engine.SCENARIOS[name].max_ticks, base.max_ticks)   # 元は変わらない

    def test_no_override_keeps_max_ticks(self):
        import battlecats_engine
        sc = make_scenario("battlecats", "basic", 5, None)
        self.assertEqual(sc.max_ticks, battlecats_engine.SCENARIOS["basic"].max_ticks)
        self.assertEqual(sc.seed, 5)

    def test_unknown_scenario(self):
        with self.assertRaises(BenchConfigError) as cm:
            make_scenario("battlecats", "nope", 1, None)
        self.assertIn("short", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
