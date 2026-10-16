"""ルールの値とカタログのテスト(要件 12.1〜12.3、設計 Rules・State)。"""
import copy
import dataclasses
import unittest

import helpers  # sys.path の設定

from arena_interface.validate import UNITS as CONTRACT_UNITS  # noqa: E402
import clash_bots  # noqa: E402
import clash_engine  # noqa: E402
from clash_engine import rules  # noqa: E402
from clash_engine.state import BuildingState, UnitState  # noqa: E402
import clash_mock  # noqa: E402

UNIT_FIELDS = ("train_cost", "train_time", "hp", "attack", "range", "attack_interval", "move_every")
BUILDING_KINDS = ("town_hall", "tower", "mine", "wall", "barracks")


class TestPackages(unittest.TestCase):
    def test_packages_exist_with_public_name_lists(self):
        self.assertIsInstance(clash_engine.__all__, list)
        self.assertIsInstance(clash_bots.__all__, list)


class TestState(unittest.TestCase):
    def test_unit_state_defaults(self):
        u = UnitState(id=1, owner=0, type="soldier", x=2, y=3, hp=90)
        self.assertEqual((u.attack_wait, u.move_wait, u.target_id, u.path, u.path_version, u.origin),
                         (0, 0, None, None, -1, None))

    def test_building_state_defaults(self):
        b = BuildingState(id=1, owner=1, type="tower", x=15, y=6, hp=220)
        self.assertEqual((b.level, b.attack_wait, b.origin), (1, 0, None))

    def test_states_are_mutable_values(self):
        u = UnitState(id=1, owner=0, type="archer", x=0, y=0, hp=45)
        u.hp -= 5
        self.assertEqual(u.hp, 40)
        self.assertEqual(UnitState(id=1, owner=0, type="archer", x=0, y=0, hp=40), u)

    def test_board_helpers(self):
        w = helpers.board("basic", units=[helpers.unit(2, 0, "soldier", 3, 3), helpers.unit(1, 1, "archer", 9, 3)],
                          buildings=[helpers.building(5, 0, "wall", 4, 4, level=2)], width=10)
        self.assertEqual([u.id for u in w.units], [1, 2])
        self.assertEqual(w.units[1].hp, rules.UNITS["soldier"].hp)
        self.assertEqual(w.buildings[0].hp, rules.BUILDINGS["wall"].levels[1].hp)
        self.assertEqual(w.scenario.width, 10)
        self.assertEqual(rules.SCENARIOS["basic"].width, 20)
        m = helpers.mirror_unit(10, w.units[1])
        self.assertEqual((m.owner, m.x, m.y), (1, 6, 3))
        self.assertEqual(helpers.mirror_cell(10, (0, 2)), (9, 2))


class TestUnits(unittest.TestCase):
    def test_two_units_match_contract(self):
        self.assertEqual(tuple(rules.UNITS), CONTRACT_UNITS["clash"])

    def test_unit_spec_fields_are_positive_ints(self):
        for name, spec in rules.UNITS.items():
            for f in UNIT_FIELDS:
                v = getattr(spec, f)
                self.assertIsInstance(v, int, (name, f))
                self.assertGreater(v, 0, (name, f))

    def test_unit_spec_is_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            rules.UNITS["soldier"].hp = 1

    def test_prefers(self):
        self.assertEqual(rules.UNITS["soldier"].prefers, "tower")
        self.assertIsNone(rules.UNITS["archer"].prefers)
        self.assertGreater(rules.UNITS["archer"].range, rules.UNITS["soldier"].range)


class TestBuildings(unittest.TestCase):
    def test_kinds_and_buildable(self):
        self.assertEqual(tuple(rules.BUILDINGS), BUILDING_KINDS)
        self.assertEqual(rules.BUILDABLE, ("tower", "mine", "wall", "barracks"))
        self.assertIsNone(rules.BUILDINGS["town_hall"].cost)
        for b in rules.BUILDABLE:
            self.assertIsInstance(rules.BUILDINGS[b].cost, int, b)
            self.assertGreater(rules.BUILDINGS[b].cost, 0, b)

    def test_levels(self):
        self.assertEqual(rules.MAX_LEVEL, 3)
        for name, spec in rules.BUILDINGS.items():
            self.assertEqual(len(spec.levels), rules.MAX_LEVEL, name)
            hps = [lv.hp for lv in spec.levels]
            self.assertEqual(hps, sorted(hps), name)
            self.assertTrue(all(h > 0 for h in hps), name)
            for lv in spec.levels[:-1]:
                self.assertIsInstance(lv.upgrade_cost, int, name)
                self.assertGreater(lv.upgrade_cost, 0, name)
            self.assertIsNone(spec.levels[-1].upgrade_cost, name)

    def test_performance_per_level(self):
        b = rules.BUILDINGS
        self.assertTrue(all(lv.attack > 0 for lv in b["tower"].levels))
        self.assertGreater(b["tower"].range, 0)
        self.assertGreater(b["tower"].attack_interval, 0)
        self.assertTrue(all(lv.income > 0 for lv in b["mine"].levels))
        self.assertEqual([lv.slots for lv in b["barracks"].levels], [1, 2, 3])
        for name in ("wall", "town_hall"):
            self.assertTrue(all(lv.attack == lv.income == lv.slots == 0 for lv in b[name].levels), name)

    def test_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            rules.BUILDINGS["tower"].cost = 1
        with self.assertRaises(dataclasses.FrozenInstanceError):
            rules.BUILDINGS["tower"].levels[0].hp = 1


class TestTownHallLevels(unittest.TestCase):
    def test_levels_and_limits(self):
        th = rules.TOWN_HALL_LEVELS
        self.assertEqual(len(th), rules.MAX_LEVEL)
        for lv in th:
            self.assertEqual(set(lv.limits), set(rules.BUILDABLE))
        for a, b in zip(th, th[1:]):
            self.assertLess(a.money_cap, b.money_cap)
            self.assertLess(a.army_cap, b.army_cap)
            for k in rules.BUILDABLE:
                self.assertLessEqual(a.limits[k], b.limits[k], k)

    def test_constants(self):
        for name in ("START_INCOME", "INCOME_EVERY", "BREAK_HP_PER_STEP", "MAX_LEVEL"):
            self.assertIsInstance(getattr(rules, name), int, name)
            self.assertGreater(getattr(rules, name), 0, name)
        self.assertIsInstance(rules.DAMAGE_SPREAD, float)
        self.assertTrue(0 <= rules.DAMAGE_SPREAD < 1)
        n, d = rules.BUILD_DEPTH_RATIO
        self.assertTrue(0 < n * 2 <= d)


class TestScenarios(unittest.TestCase):
    def test_names_match_mock(self):
        self.assertEqual(set(rules.SCENARIOS), set(clash_mock.SCENARIOS))
        self.assertEqual(set(rules.SCENARIOS), {"basic", "short", "wide"})
        for name, sc in rules.SCENARIOS.items():
            self.assertEqual(sc.name, name)

    def test_fields_include_mock_and_replace_works(self):
        names = [f.name for f in dataclasses.fields(rules.Scenario)]
        mock_names = [f.name for f in dataclasses.fields(clash_mock.Scenario)]
        self.assertEqual(names[:len(mock_names)], mock_names)
        self.assertEqual(names[len(mock_names):], ["obstacles"])
        sc = dataclasses.replace(rules.SCENARIOS["basic"], seed=42, max_ticks=50)
        self.assertEqual((sc.name, sc.seed, sc.max_ticks), ("basic", 42, 50))
        self.assertEqual(rules.SCENARIOS["basic"].seed, 1)

    def test_widths_are_even_and_short_is_short(self):
        for name, sc in rules.SCENARIOS.items():
            self.assertEqual(sc.width % 2, 0, name)
        self.assertLess(rules.SCENARIOS["short"].max_ticks, rules.SCENARIOS["basic"].max_ticks)
        self.assertEqual(rules.SCENARIOS["short"].obstacles, ())

    def test_obstacles_inside_map(self):
        for name, sc in rules.SCENARIOS.items():
            for x, y in sc.obstacles:
                self.assertTrue(0 <= x < sc.width // 2 and 0 <= y < sc.height, (name, x, y))

    def test_resolve(self):
        self.assertIs(rules.resolve_scenario("wide"), rules.SCENARIOS["wide"])
        sc = dataclasses.replace(rules.SCENARIOS["basic"], seed=9)
        self.assertIs(rules.resolve_scenario(sc), sc)


class TestCatalog(unittest.TestCase):
    def test_common_items_from_constants(self):
        c = rules.catalog("basic")
        sc = rules.SCENARIOS["basic"]
        th1 = rules.TOWN_HALL_LEVELS[0]
        self.assertEqual(c["game"], "clash")
        self.assertEqual(c["money_cap"], th1.money_cap)
        self.assertEqual(c["income_every"], rules.INCOME_EVERY)
        self.assertEqual(c["max_ticks"], sc.max_ticks)
        self.assertEqual(c["interval"], sc.interval)
        self.assertEqual(c["state_interval"], sc.state_interval)
        self.assertEqual(c["start_money"], sc.start_money)
        self.assertEqual(c["start_income"], rules.START_INCOME)
        self.assertEqual(c["town_hall_hp"], rules.BUILDINGS["town_hall"].levels[0].hp)
        self.assertEqual(c["mine_income"], rules.BUILDINGS["mine"].levels[0].income)
        t = rules.BUILDINGS["tower"]
        self.assertEqual(c["tower"], {"damage": t.levels[0].attack, "range": t.range, "every": t.attack_interval})
        self.assertEqual(c["map"], {"width": sc.width, "height": sc.height})
        self.assertEqual(c["upgrade"], {"max_level": rules.MAX_LEVEL})
        self.assertEqual(c["damage_spread"], rules.DAMAGE_SPREAD)
        self.assertEqual(c["break_hp_per_step"], rules.BREAK_HP_PER_STEP)

    def test_units(self):
        c = rules.catalog()
        self.assertEqual(list(c["units"]), list(rules.UNITS))
        for name, spec in rules.UNITS.items():
            u = c["units"][name]
            for f in UNIT_FIELDS:
                self.assertEqual(u[f], getattr(spec, f), (name, f))
            self.assertEqual(u["damage"], spec.attack)
            self.assertEqual(u["prefers"], spec.prefers)

    def test_buildings(self):
        c = rules.catalog()
        self.assertEqual(list(c["buildings"]), list(rules.BUILDABLE))
        for name in rules.BUILDABLE:
            spec = rules.BUILDINGS[name]
            b = c["buildings"][name]
            self.assertEqual(b["cost"], spec.cost)
            self.assertEqual(b["hp"], spec.levels[0].hp)
            self.assertEqual(b["levels"], [{"hp": lv.hp, "upgrade_cost": lv.upgrade_cost, "attack": lv.attack,
                                            "income": lv.income, "slots": lv.slots} for lv in spec.levels])

    def test_town_hall_levels(self):
        levels = rules.catalog()["town_hall"]["levels"]
        th = rules.BUILDINGS["town_hall"]
        self.assertEqual(len(levels), rules.MAX_LEVEL)
        for i, (got, lv) in enumerate(zip(levels, rules.TOWN_HALL_LEVELS)):
            self.assertEqual(got, {"hp": th.levels[i].hp, "upgrade_cost": th.levels[i].upgrade_cost,
                                   "money_cap": lv.money_cap, "army_cap": lv.army_cap, "limits": dict(lv.limits)})

    def test_map_ranges_and_positions(self):
        for name, sc in rules.SCENARIOS.items():
            c = rules.catalog(name)
            w, h = sc.width, sc.height
            bd = w * 2 // 5
            self.assertEqual(c["build_x_range"], [[0, bd - 1], [w - bd, w - 1]], name)
            self.assertEqual(c["deploy_x_range"], [[0, w // 2 - 1], [w // 2, w - 1]], name)
            self.assertEqual(c["town_hall_positions"], [[1, h // 2], [w - 2, h // 2]], name)
            expect = sorted([[x, y] for x, y in sc.obstacles] + [[w - 1 - x, y] for x, y in sc.obstacles])
            self.assertEqual(sorted(c["obstacles"]), expect, name)

    def test_basic_values_match_design(self):
        c = rules.catalog("basic")
        self.assertEqual(c["build_x_range"], [[0, 7], [12, 19]])
        self.assertEqual(c["town_hall_positions"], [[1, 6], [18, 6]])
        self.assertIn([11, 2], c["obstacles"])

    def test_scenario_object_and_name(self):
        sc = dataclasses.replace(rules.SCENARIOS["basic"], max_ticks=77, interval=3, state_interval=6, width=10)
        c = rules.catalog(sc)
        self.assertEqual((c["max_ticks"], c["interval"], c["state_interval"]), (77, 3, 6))
        self.assertEqual(c["map"]["width"], 10)
        self.assertEqual(rules.catalog("short")["max_ticks"], rules.SCENARIOS["short"].max_ticks)

    def test_mock_keys_that_apply_have_same_names_and_meaning(self):
        for name in rules.SCENARIOS:
            real = rules.catalog(name)
            mock = clash_mock.catalog(name)
            for key in mock:
                self.assertIn(key, real, key)
                self.assertIs(type(real[key]), type(mock[key]), key)
            for u in mock["units"]:
                self.assertTrue(set(mock["units"][u]) <= set(real["units"][u]), u)
            for b in mock["buildings"]:
                self.assertTrue(set(mock["buildings"][b]) <= set(real["buildings"][b]), b)
            self.assertEqual(set(real["tower"]), set(mock["tower"]))
            self.assertEqual(set(real["upgrade"]), {"max_level"})
            self.assertEqual(real["upgrade"]["max_level"], mock["upgrade"]["max_level"])
            self.assertEqual(real["map"], mock["map"])
            self.assertEqual(len(real["build_x_range"]), 2)

    def test_returns_new_dict_and_mutation_does_not_change_constants(self):
        before = copy.deepcopy(rules.catalog("wide"))
        c = rules.catalog("wide")
        c["units"]["soldier"]["hp"] = 1
        c["buildings"]["tower"]["levels"][0]["hp"] = 1
        c["town_hall"]["levels"][0]["limits"]["tower"] = 99
        c["obstacles"].clear()
        c["build_x_range"][0][0] = 5
        c["money_cap"] = 0
        self.assertEqual(rules.catalog("wide"), before)
        self.assertEqual(rules.UNITS["soldier"].hp, before["units"]["soldier"]["hp"])
        self.assertEqual(rules.TOWN_HALL_LEVELS[0].limits["tower"], before["town_hall"]["levels"][0]["limits"]["tower"])
        self.assertIsNot(rules.catalog(), rules.catalog())

    def test_unknown_scenario_is_japanese_value_error_with_choices(self):
        for bad in ("nope", None):
            with self.assertRaises(ValueError) as cm:
                rules.catalog(bad)
            msg = str(cm.exception)
            self.assertIn("シナリオ", msg)
            for name in rules.SCENARIOS:
                self.assertIn(name, msg)
        with self.assertRaises(ValueError) as cm:
            rules.resolve_scenario("nope")
        self.assertIn("nope", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
