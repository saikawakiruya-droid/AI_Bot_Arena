"""ルールの値とカタログのテスト(要件 7.1〜7.3、設計 Rules)。"""
import dataclasses
import unittest

import helpers  # sys.path の設定

from arena_interface.validate import UNITS as CONTRACT_UNITS  # noqa: E402
from battlecats_engine import rules  # noqa: E402
import battlecats_mock  # noqa: E402

UNIT_FIELDS = ("cost", "hp", "attack", "range", "attack_interval", "speed", "spawn_cooldown")


class TestUnits(unittest.TestCase):
    def test_three_units_match_contract(self):
        self.assertEqual(set(rules.UNITS), set(CONTRACT_UNITS["battlecats"]))

    def test_unit_spec_fields_are_positive_ints(self):
        for name, spec in rules.UNITS.items():
            for f in UNIT_FIELDS:
                v = getattr(spec, f)
                self.assertIsInstance(v, int, (name, f))
                self.assertGreater(v, 0, (name, f))

    def test_unit_spec_is_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            rules.UNITS["swordsman"].cost = 1

    def test_archer_has_longest_range(self):
        self.assertGreater(rules.UNITS["archer"].range, rules.UNITS["swordsman"].range)
        self.assertGreater(rules.UNITS["archer"].range, rules.UNITS["shield"].range)


class TestConstants(unittest.TestCase):
    def test_economy_lane_random_constants_exist(self):
        for name in ("LANE_LENGTH", "UNIT_LIMIT", "INCOME_EVERY", "MONEY_CAP", "START_INCOME",
                     "UPGRADE_INCOME_COST", "UPGRADE_INCOME_STEP", "INCOME_CAP", "SPAWN_JITTER"):
            self.assertIsInstance(getattr(rules, name), int, name)
            self.assertGreaterEqual(getattr(rules, name), 0, name)
        self.assertIsInstance(rules.DAMAGE_SPREAD, float)
        self.assertTrue(0 <= rules.DAMAGE_SPREAD < 1)

    def test_income_cap_reachable(self):
        self.assertLessEqual(rules.START_INCOME, rules.INCOME_CAP)


class TestScenarios(unittest.TestCase):
    def test_names_match_mock(self):
        self.assertEqual(set(rules.SCENARIOS), set(battlecats_mock.SCENARIOS))
        self.assertEqual(set(rules.SCENARIOS), {"basic", "short", "decisive"})
        for name, sc in rules.SCENARIOS.items():
            self.assertEqual(sc.name, name)

    def test_fields_match_mock_and_replace_works(self):
        names = [f.name for f in dataclasses.fields(rules.Scenario)]
        mock_names = [f.name for f in dataclasses.fields(battlecats_mock.Scenario)]
        self.assertEqual(names, mock_names)
        sc = dataclasses.replace(rules.SCENARIOS["basic"], seed=42, max_ticks=50)
        self.assertEqual((sc.name, sc.seed, sc.max_ticks), ("basic", 42, 50))
        self.assertEqual(rules.SCENARIOS["basic"].seed, 1)

    def test_short_is_short_and_decisive_has_low_base_hp(self):
        self.assertLess(rules.SCENARIOS["short"].max_ticks, rules.SCENARIOS["basic"].max_ticks)
        self.assertLess(rules.SCENARIOS["decisive"].base_hp, rules.SCENARIOS["basic"].base_hp)


class TestCatalog(unittest.TestCase):
    def test_items_and_values_from_constants(self):
        c = rules.catalog("basic")
        sc = rules.SCENARIOS["basic"]
        self.assertEqual(c["game"], "battlecats")
        self.assertEqual(c["money_cap"], rules.MONEY_CAP)
        self.assertEqual(c["income_every"], rules.INCOME_EVERY)
        self.assertEqual(c["max_ticks"], sc.max_ticks)
        self.assertEqual(c["interval"], sc.interval)
        self.assertEqual(c["state_interval"], sc.state_interval)
        self.assertEqual(c["unit_limit"], rules.UNIT_LIMIT)
        self.assertEqual(c["upgrade_income"], {"cost": rules.UPGRADE_INCOME_COST,
                                               "step": rules.UPGRADE_INCOME_STEP,
                                               "cap": rules.INCOME_CAP})
        self.assertEqual(c["lane_length"], rules.LANE_LENGTH)
        self.assertEqual(c["start_income"], rules.START_INCOME)
        self.assertNotIn("base_attack_every", c)

    def test_unit_values_from_unit_specs(self):
        c = rules.catalog()
        self.assertEqual(set(c["units"]), set(rules.UNITS))
        for name, spec in rules.UNITS.items():
            u = c["units"][name]
            for f in UNIT_FIELDS:
                self.assertEqual(u[f], getattr(spec, f), (name, f))
            self.assertEqual(u["base_damage"], spec.attack)

    def test_scenario_object_and_name(self):
        sc = dataclasses.replace(rules.SCENARIOS["basic"], max_ticks=77, interval=3, state_interval=6)
        c = rules.catalog(sc)
        self.assertEqual((c["max_ticks"], c["interval"], c["state_interval"]), (77, 3, 6))
        self.assertEqual(rules.catalog("short")["max_ticks"], rules.SCENARIOS["short"].max_ticks)

    def test_mock_keys_that_apply_have_same_names(self):
        real = rules.catalog()
        mock = battlecats_mock.catalog()
        for key in mock:
            if key == "base_attack_every":  # 本物のルールに一律の値が無い(7.3)
                continue
            self.assertIn(key, real, key)
            self.assertIs(type(real[key]), type(mock[key]), key)
        self.assertEqual(set(mock["upgrade_income"]), set(real["upgrade_income"]))
        for name in mock["units"]:
            self.assertTrue(set(mock["units"][name]) <= set(real["units"][name]), name)

    def test_unknown_scenario_is_japanese_value_error_with_choices(self):
        with self.assertRaises(ValueError) as cm:
            rules.catalog("nope")
        msg = str(cm.exception)
        self.assertIn("nope", msg)
        self.assertIn("シナリオ", msg)
        for name in rules.SCENARIOS:
            self.assertIn(name, msg)

    def test_mutating_returned_catalog_does_not_change_constants(self):
        c = rules.catalog()
        c["money_cap"] = -1
        c["units"]["swordsman"]["cost"] = -1
        c["upgrade_income"]["cost"] = -1
        c2 = rules.catalog()
        self.assertEqual(c2["money_cap"], rules.MONEY_CAP)
        self.assertEqual(c2["units"]["swordsman"]["cost"], rules.UNITS["swordsman"].cost)
        self.assertEqual(c2["upgrade_income"]["cost"], rules.UPGRADE_INCOME_COST)
        self.assertGreater(rules.UNITS["swordsman"].cost, 0)


class TestPackagesAndHelpers(unittest.TestCase):
    def test_packages_import(self):
        import battlecats_engine
        import battlecats_bots
        self.assertIsInstance(battlecats_engine.__all__, list)
        self.assertIsInstance(battlecats_bots.__all__, list)

    def test_helpers(self):
        bot = helpers.RecordingBot()
        self.assertEqual(bot.decide({"tick": 0}), {"action": "wait"})
        self.assertEqual(bot.calls, [{"tick": 0}])
        m = battlecats_mock.Match(battlecats_mock.SCENARIOS["short"])
        bots = [helpers.RecordingBot(), helpers.RecordingBot()]
        r = helpers.drive(m, bots)
        self.assertEqual(len(helpers.fingerprint(r)), 64)
        self.assertGreater(len(bots[0].calls), 0)
        self.assertEqual([o["tick"] for o in bots[0].calls], [o["tick"] for o in bots[1].calls])


if __name__ == "__main__":
    unittest.main()
