import json
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import temp_dir

import battlecats_mock
import clash_mock
from arena_runner.conditions import (CONDITIONS_DIR, ConditionSet, ConditionSplit, default_condition_path,
                                     load_condition_set)
from arena_runner.errors import ConfigError
from arena_runner.store import Store
from arena_runner.types import BotRef

SCENARIOS = {"battlecats": sorted(battlecats_mock.SCENARIOS), "clash": sorted(clash_mock.SCENARIOS)}
# 組み込みボットの登録表(design.md BuiltinBots。すべて版1)
BUILTINS = {"battlecats": {"idle": 1, "rush": 1, "eco": 1, "random": 1},
            "clash": {"idle": 1, "turtle": 1, "raider": 1}}
MIN_HOLDOUT_PAIRS = 20   # DecisionRule.min_holdout_pairs の既定値


def scenarios_of(game):
    if game not in SCENARIOS:
        raise ConfigError(f"未知のゲーム {game}", "battlecats / clash")
    return SCENARIOS[game]


def builtins_of(game):
    return BUILTINS.get(game, {})


def _base():
    return {"id": "battlecats-test", "game": "battlecats",
            "dev": {"opponents": ["builtin:idle@1", "builtin:rush@1"], "scenarios": ["basic"], "seeds": [1, 2]},
            "holdout": {"opponents": ["builtin:random@1"], "scenarios": ["decisive"], "seeds": [9001, 9002]},
            "holdout_reuse_warn": 5}


class ConditionTestBase(unittest.TestCase):
    def setUp(self):
        self.dir = temp_dir(self)
        self.store = Store(self.dir / "runner.sqlite")
        self.addCleanup(self.store.close)

    def load(self, data):
        p = self.dir / "cond.json"
        p.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")
        return load_condition_set(p, self.store, scenarios_of, builtins_of)

    def assertRejected(self, data, *words):
        with self.assertRaises(ConfigError) as cm:
            self.load(data)
        msg = str(cm.exception)
        for w in words:
            self.assertIn(w, msg)
        return msg


class LoadTests(ConditionTestBase):
    def test_loads_dev_and_holdout(self):
        cs = self.load(_base())
        self.assertIsInstance(cs, ConditionSet)
        self.assertEqual((cs.id, cs.game, cs.holdout_reuse_warn), ("battlecats-test", "battlecats", 5))
        self.assertEqual(cs.dev, ConditionSplit((BotRef("builtin", "idle", 1), BotRef("builtin", "rush", 1)),
                                                ("basic",), (1, 2)))
        self.assertEqual(cs.holdout.opponents, (BotRef("builtin", "random", 1),))
        self.assertEqual(cs.holdout.scenarios, ("decisive",))
        self.assertEqual(cs.holdout.seeds, (9001, 9002))

    def test_reuse_warn_has_default(self):
        data = _base()
        del data["holdout_reuse_warn"]
        self.assertEqual(self.load(data).holdout_reuse_warn, 20)

    def test_script_opponent_must_be_registered(self):
        data = _base()
        data["holdout"]["opponents"].append("script:my_bot@1")
        self.assertRejected(data, "script:my_bot@1")
        self.store.register_version("my_bot", "x = 1", None, "")
        self.assertIn(BotRef("script", "my_bot", 1), self.load(data).holdout.opponents)

    def test_holdout_pair_count(self):
        cs = self.load(_base())
        self.assertEqual(cs.holdout_pairs(), 1 * 1 * 2 * 2)


class RejectTests(ConditionTestBase):
    def test_overlapping_seeds_show_values(self):
        data = _base()
        data["dev"]["seeds"] = [1, 2, 9001, 9002]
        msg = self.assertRejected(data, "重なって", "9001", "9002")
        self.assertNotIn(" 1,", msg)

    def test_empty_holdout_lists(self):
        for key in ("opponents", "scenarios", "seeds"):
            with self.subTest(key=key):
                data = _base()
                data["holdout"][key] = []
                self.assertRejected(data, "holdout", key)

    def test_missing_items(self):
        for path in (("holdout",), ("dev",), ("id",), ("game",), ("holdout", "seeds"), ("dev", "opponents")):
            with self.subTest(path=path):
                data = _base()
                target = data
                for k in path[:-1]:
                    target = target[k]
                del target[path[-1]]
                self.assertRejected(data, path[-1])

    def test_name_only_opponent(self):
        data = _base()
        data["dev"]["opponents"] = ["rush"]
        self.assertRejected(data, "rush", "固定の版", "builtin:rush@1")

    def test_unknown_scenario_shows_choices(self):
        data = _base()
        data["holdout"]["scenarios"] = ["nowhere"]
        self.assertRejected(data, "nowhere", "basic", "decisive")

    def test_nonexistent_versions(self):
        for ref in ("builtin:rush@2", "builtin:ghost@1", "script:nobody@1"):
            with self.subTest(ref=ref):
                data = _base()
                data["dev"]["opponents"] = [ref]
                self.assertRejected(data, ref)

    def test_unknown_game(self):
        data = _base()
        data["game"] = "chess"
        self.assertRejected(data, "chess")

    def test_bad_values(self):
        cases = [("seeds", ["1"]), ("seeds", [True]), ("seeds", "1,2"), ("scenarios", [3]), ("opponents", "builtin:rush@1")]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                data = _base()
                data["dev"][key] = value
                self.assertRejected(data, key)
        for bad in (0, -1, 1.5, "3"):
            with self.subTest(warn=bad):
                data = _base()
                data["holdout_reuse_warn"] = bad
                self.assertRejected(data, "holdout_reuse_warn")

    def test_broken_file(self):
        self.assertRejected("{not json", "cond.json")
        self.assertRejected(json.dumps([1]), "cond.json")
        with self.assertRaises(ConfigError):
            load_condition_set(self.dir / "missing.json", self.store, scenarios_of, builtins_of)


class BundledTests(ConditionTestBase):
    def test_bundled_files_pass_validation(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                path = default_condition_path(game)
                self.assertEqual(path, CONDITIONS_DIR / f"{game}.json")
                self.assertEqual(CONDITIONS_DIR.parent.name, "runner")
                cs = load_condition_set(path, self.store, scenarios_of, builtins_of)
                self.assertEqual(cs.game, game)
                self.assertGreaterEqual(cs.holdout_pairs(), MIN_HOLDOUT_PAIRS)
                for split in (cs.dev, cs.holdout):
                    self.assertTrue(all(r.kind == "builtin" for r in split.opponents))
                self.assertFalse(set(cs.dev.seeds) & set(cs.holdout.seeds))

    def test_bundled_ids_are_distinct(self):
        ids = {load_condition_set(default_condition_path(g), self.store, scenarios_of, builtins_of).id
               for g in ("battlecats", "clash")}
        self.assertEqual(len(ids), 2)


if __name__ == "__main__":
    unittest.main()
