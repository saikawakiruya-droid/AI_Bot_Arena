import dataclasses
import json
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import temp_dir

from arena_runner.errors import (ConfigError, LimitExceededError, RunnerError,
                                 SandboxUnavailableError, StoreError)
from arena_runner.settings import (ABSOLUTE_LIMITS, DEFAULT_ENGINE_MODULES, RunLimits,
                                   SandboxSettings, Settings, load_settings)
from arena_runner.types import BotRef, MatchRecord, MatchSpec, SeatStats, TournamentResult


class RunLimitsTests(unittest.TestCase):
    def test_defaults(self):
        lim = RunLimits()
        self.assertEqual(lim.max_matches, 500)
        self.assertEqual(lim.max_wall_seconds, 1800)
        self.assertEqual(lim.parallelism, 1)
        self.assertEqual(lim.decision_timeout_s, 1.0)
        self.assertEqual(lim.match_think_budget_s, 30.0)
        self.assertEqual(lim.startup_timeout_s, 30.0)
        lim.validate()

    def test_absolute_limits(self):
        self.assertEqual(ABSOLUTE_LIMITS, {
            "max_matches": 10000, "max_wall_seconds": 21600, "parallelism": 8,
            "decision_timeout_s": 10.0, "match_think_budget_s": 600.0, "startup_timeout_s": 120.0,
        })

    def test_values_at_absolute_limit_are_ok(self):
        RunLimits(**ABSOLUTE_LIMITS).validate()

    def test_non_positive_values_are_rejected_in_japanese(self):
        for field in ABSOLUTE_LIMITS:
            for bad in (0, -1):
                with self.subTest(field=field, value=bad):
                    with self.assertRaises(ConfigError) as cm:
                        dataclasses.replace(RunLimits(), **{field: bad}).validate()
                    msg = str(cm.exception)
                    self.assertIn(field, msg)
                    self.assertIn("正の数", msg)

    def test_over_absolute_limit_is_rejected_in_japanese(self):
        for field, cap in ABSOLUTE_LIMITS.items():
            with self.subTest(field=field):
                with self.assertRaises(ConfigError) as cm:
                    dataclasses.replace(RunLimits(), **{field: cap * 2}).validate()
                msg = str(cm.exception)
                self.assertIn(field, msg)
                self.assertIn(str(cap), msg)
                self.assertIn("上限", msg)

    def test_non_numbers_are_rejected(self):
        for bad in ("10", None, True, float("nan"), float("inf")):
            with self.subTest(value=bad):
                with self.assertRaises(ConfigError):
                    RunLimits(max_wall_seconds=bad).validate()

    def test_integer_fields_reject_fractions(self):
        for field in ("max_matches", "parallelism"):
            with self.subTest(field=field):
                with self.assertRaises(ConfigError):
                    dataclasses.replace(RunLimits(), **{field: 1.5}).validate()


class SandboxSettingsTests(unittest.TestCase):
    def test_defaults(self):
        s = SandboxSettings()
        self.assertEqual(s.image, "python:3.12-slim")
        self.assertEqual(s.memory, "256m")
        self.assertEqual(s.cpus, "1.0")
        self.assertEqual(s.pids_limit, 64)
        self.assertEqual(s.tmpfs_size, "16m")
        self.assertEqual(s.max_line_bytes, 65536)
        self.assertEqual(s.max_source_bytes, 262144)
        self.assertEqual(s.user, "65534:65534")
        self.assertFalse(s.user.startswith("0"))


class SettingsTests(unittest.TestCase):
    def test_default_engines(self):
        self.assertEqual(DEFAULT_ENGINE_MODULES, {"battlecats": "battlecats_mock", "clash": "clash_mock"})
        self.assertEqual(Settings().engine_modules, DEFAULT_ENGINE_MODULES)

    def test_missing_config_file_uses_defaults(self):
        s = load_settings(temp_dir(self) / "config.json")
        self.assertEqual(s.engine_modules, DEFAULT_ENGINE_MODULES)

    def test_config_file_overrides_engines(self):
        p = temp_dir(self) / "config.json"
        p.write_text(json.dumps({"engines": {"battlecats": "battlecats_real"}}), encoding="utf-8")
        s = load_settings(p)
        self.assertEqual(s.engine_modules, {"battlecats": "battlecats_real", "clash": "clash_mock"})

    def test_config_file_can_add_game(self):
        p = temp_dir(self) / "config.json"
        p.write_text(json.dumps({"engines": {"tower": "tower_engine"}}), encoding="utf-8")
        self.assertEqual(load_settings(p).engine_modules["tower"], "tower_engine")

    def test_broken_config_file_is_japanese_error(self):
        cases = ["{not json", json.dumps([1]), json.dumps({"engines": ["a"]}),
                 json.dumps({"engines": {"battlecats": 3}}), json.dumps({"engines": {"battlecats": ""}})]
        for text in cases:
            with self.subTest(text=text):
                p = temp_dir(self) / "config.json"
                p.write_text(text, encoding="utf-8")
                with self.assertRaises(ConfigError) as cm:
                    load_settings(p)
                self.assertIn("config.json", str(cm.exception))

    def test_default_path_is_runner_config(self):
        from arena_runner.settings import DEFAULT_CONFIG_PATH
        self.assertEqual(DEFAULT_CONFIG_PATH.name, "config.json")
        self.assertEqual(DEFAULT_CONFIG_PATH.parent.name, "runner")


class BotRefTests(unittest.TestCase):
    def test_parse_and_format(self):
        for text, ref in (("builtin:rush@1", BotRef("builtin", "rush", 1)),
                          ("script:my_bot@3", BotRef("script", "my_bot", 3))):
            with self.subTest(text=text):
                self.assertEqual(BotRef.parse(text), ref)
                self.assertEqual(str(ref), text)
                self.assertEqual(BotRef.parse(str(ref)), ref)

    def test_invalid_notation_is_japanese_error(self):
        for text in ("rush@1", "builtin:rush", "builtin:rush@0", "builtin:rush@-1", "builtin:rush@x",
                     "docker:rush@1", "builtin:@1", "builtin:ru sh@1", "", "builtin:rush@1@2"):
            with self.subTest(text=text):
                with self.assertRaises(ConfigError) as cm:
                    BotRef.parse(text)
                msg = str(cm.exception)
                self.assertIn("builtin:rush@1", msg)  # 正しい表記の例を示す
                self.assertIn("表記", msg)

    def test_is_frozen_and_hashable(self):
        ref = BotRef("builtin", "rush", 1)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            ref.name = "x"
        self.assertEqual(len({ref, BotRef.parse("builtin:rush@1")}), 1)


class SharedTypesTests(unittest.TestCase):
    def test_match_record_shape(self):
        a, b = BotRef("builtin", "rush", 1), BotRef("script", "my_bot", 3)
        spec = MatchSpec(index=0, game="battlecats", scenario="basic", seed=7, seats=(a, b),
                         split="dev", pair_key="builtin:rush@1|basic|7|1")
        stats = SeatStats(actions=3, invalid=1, spent=50, damage_dealt=10, damage_taken=4,
                          anomalies=1, anomaly_kinds={"timeout": 1})
        rec = MatchRecord(spec=spec, winner=None, ticks=100, seats=(stats, SeatStats()),
                          rules_fingerprint="abc", replay_path=None, engine_error=None)
        self.assertEqual(rec.seats[1].actions, 0)
        self.assertEqual(rec.seats[1].anomaly_kinds, {})
        res = TournamentResult(records=[rec], truncated=False, elapsed_s=1.5)
        self.assertEqual(res.records[0].spec.seats[1].name, "my_bot")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            spec.seed = 8


class ErrorTests(unittest.TestCase):
    def test_str_has_cause_and_next_step(self):
        e = RunnerError("Docker が見つかりません。", "Docker Desktop を導入してください。")
        self.assertIn("Docker が見つかりません。", str(e))
        self.assertIn("Docker Desktop を導入してください。", str(e))
        self.assertEqual(e.message_ja, "Docker が見つかりません。")
        self.assertEqual(e.hint_ja, "Docker Desktop を導入してください。")

    def test_without_hint(self):
        self.assertEqual(str(RunnerError("原因です。")), "原因です。")

    def test_subclasses(self):
        for cls in (ConfigError, LimitExceededError, SandboxUnavailableError, StoreError):
            self.assertTrue(issubclass(cls, RunnerError), cls)

    def test_sandbox_error_carries_status(self):
        status = object()
        e = SandboxUnavailableError("動いていません。", "Docker Desktop を起動してください。", status=status)
        self.assertIs(e.status, status)
        self.assertIn("起動してください", str(e))

    def test_limit_error_message(self):
        e = LimitExceededError.for_matches(1200, 500)
        msg = str(e)
        for word in ("1200", "500", "減らす"):
            self.assertIn(word, msg)

    def test_config_errors_from_limits_have_next_step(self):
        with self.assertRaises(ConfigError) as cm:
            RunLimits(parallelism=0).validate()
        self.assertTrue(cm.exception.hint_ja)

    def test_errors_exported_from_package(self):
        import arena_runner
        for name in ("RunnerError", "ConfigError", "LimitExceededError", "SandboxUnavailableError",
                     "StoreError", "RunLimits"):
            self.assertIn(name, arena_runner.__all__)
            self.assertTrue(hasattr(arena_runner, name))


if __name__ == "__main__":
    unittest.main()
