"""スクリプト型ボットの窓口と、行動の実行可否の判定のテスト(要件 13.1・13.4・15.2、設計 ScriptBot / Feasibility)。

エンジンの判定との一致は 4.1 で本物の試合を通して確かめる。ここでは観測とカタログの辞書だけで確かめる。
"""
import copy
import pathlib
import unittest

import helpers  # sys.path の設定

from clash_bots import ScriptBot, can_execute  # noqa: E402
from clash_engine.rules import catalog  # noqa: E402

CAT = catalog("basic")  # 幅20・高さ12。建設範囲 x 0..7(先手)/ 12..19(後手)、出撃範囲 x 0..9 / 10..19


def obs(player=0, **changes):
    """先手(または後手)の小さな観測。タウンホールと兵舎を1つずつ持ち、資金は十分。"""
    th_x = 1 if player == 0 else 18
    o = {
        "game": "clash", "tick": 5, "player": player, "money": 1000, "income": 6,
        "my_base_hp": 600, "enemy_base_hp": 600,
        "my_units": [], "enemy_units": [],
        "available_actions": ["build", "upgrade", "train", "deploy", "wait"],
        "map": {"width": 20, "height": 12, "obstacles": [[8, 2], [11, 2]]},
        "my_buildings": [
            {"id": 1, "type": "town_hall", "x": th_x, "y": 6, "hp": 600, "level": 1},
            {"id": 3, "type": "barracks", "x": th_x + (1 if player == 0 else -1), "y": 3, "hp": 200, "level": 1},
        ],
        "enemy_buildings": [
            {"id": 2, "type": "town_hall", "x": 19 - th_x, "y": 6, "hp": 600, "level": 1},
        ],
        "trained": 1,
        "trained_units": {"soldier": 1, "archer": 0},
        "training": [],
    }
    o.update(changes)
    return o


def build(b, x, y):
    return {"action": "build", "building": b, "x": x, "y": y}


def deploy(u, x, y):
    return {"action": "deploy", "unit": u, "x": x, "y": y}


TRAIN = {"action": "train", "unit": "soldier"}


class TestScriptBot(unittest.TestCase):
    def test_function_becomes_bot_with_name(self):
        seen = []

        def decide(o):
            seen.append(o)
            return {"action": "wait"}

        bot = ScriptBot(decide, name="my")
        o = obs()
        self.assertEqual(bot.name, "my")
        self.assertEqual(bot.decide(o), {"action": "wait"})
        self.assertIs(seen[0], o)

    def test_default_name(self):
        self.assertEqual(ScriptBot(lambda o: {"action": "wait"}).name, "script")

    def test_return_value_is_passed_through(self):
        weird = {"action": "fly"}
        self.assertIs(ScriptBot(lambda o: weird).decide(obs()), weird)

    def test_exception_propagates(self):
        def boom(o):
            raise RuntimeError("壊れた")

        with self.assertRaises(RuntimeError):
            ScriptBot(boom).decide(obs())

    def test_plays_a_real_match(self):
        """そのまま試合に参加できる(エンジンの試合が入ったら、本物の試合で回す)。"""
        try:
            from clash_engine import run_match  # noqa: F401
        except ImportError:
            self.skipTest("本物の試合はまだ無い(4.1 で確かめる)")
        r = run_match([ScriptBot(lambda o: {"action": "wait"}, "a"), ScriptBot(lambda o: {"action": "wait"}, "b")], "short")
        self.assertIsNotNone(r.summary)

    def test_bots_do_not_import_engine(self):
        root = pathlib.Path(helpers.ROOT) / "game-clash" / "clash_bots"
        for name in ("script_bot.py", "feasibility.py"):
            src = (root / name).read_text(encoding="utf-8")
            self.assertNotIn("clash_engine", src, name)
            self.assertNotIn("clash_mock", src, name)


class TestFormat(unittest.TestCase):
    def test_wait_always(self):
        self.assertTrue(can_execute({"action": "wait"}, obs(money=0), CAT))
        self.assertTrue(can_execute({"action": "wait"}, {}, {}))

    def test_bad_format_is_false(self):
        for a in (None, "wait", {}, {"action": "spawn", "unit": "soldier"},
                  {"action": "build", "building": "town_hall", "x": 2, "y": 2},
                  {"action": "build", "building": "tower", "x": "2", "y": 2},
                  {"action": "build", "building": "tower", "x": True, "y": 2},
                  {"action": "train", "unit": "dragon"},
                  {"action": "deploy", "unit": "soldier", "x": 2},
                  {"action": "upgrade"}, {"action": "upgrade", "building_id": "1"}):
            self.assertFalse(can_execute(a, obs(), CAT), a)


class TestBuild(unittest.TestCase):
    def test_ok(self):
        self.assertTrue(can_execute(build("tower", 3, 3), obs(), CAT))
        self.assertTrue(can_execute(build("tower", 15, 3), obs(player=1), CAT))

    def test_range(self):
        for x, y in ((8, 3), (12, 3), (-1, 3), (3, -1), (3, 12), (25, 3)):
            self.assertFalse(can_execute(build("tower", x, y), obs(), CAT), (x, y))
        self.assertTrue(can_execute(build("tower", 7, 11), obs(), CAT))
        self.assertTrue(can_execute(build("tower", 0, 0), obs(), CAT))
        # 後手は右側だけ
        self.assertFalse(can_execute(build("tower", 3, 3), obs(player=1), CAT))
        self.assertFalse(can_execute(build("tower", 11, 3), obs(player=1), CAT))
        self.assertTrue(can_execute(build("tower", 12, 3), obs(player=1), CAT))

    def test_occupied_by_buildings_and_terrain(self):
        o = obs(map={"width": 20, "height": 12, "obstacles": [[4, 4]]},
                enemy_buildings=[{"id": 2, "type": "wall", "x": 5, "y": 5, "hp": 150, "level": 1}])
        self.assertFalse(can_execute(build("wall", 1, 6), o, CAT))  # 自分のタウンホール
        self.assertFalse(can_execute(build("wall", 2, 3), o, CAT))  # 自分の兵舎
        self.assertFalse(can_execute(build("wall", 5, 5), o, CAT))  # 敵の建物
        self.assertFalse(can_execute(build("wall", 4, 4), o, CAT))  # 地形
        self.assertTrue(can_execute(build("wall", 4, 5), o, CAT))

    def test_units_do_not_occupy(self):
        o = obs(my_units=[{"id": 9, "type": "soldier", "x": 3, "y": 3, "hp": 90}])
        self.assertTrue(can_execute(build("wall", 3, 3), o, CAT))

    def test_building_limit_by_town_hall_level(self):
        o = obs()
        self.assertFalse(can_execute(build("barracks", 4, 4), o, CAT))  # レベル1の兵舎の上限は1
        o["my_buildings"][0]["level"] = 2
        self.assertTrue(can_execute(build("barracks", 4, 4), o, CAT))   # レベル2は2
        towers = [{"id": 10 + i, "type": "tower", "x": 0, "y": i, "hp": 220, "level": 1} for i in range(2)]
        o = obs()
        o["my_buildings"] += towers
        self.assertFalse(can_execute(build("tower", 4, 4), o, CAT))
        self.assertTrue(can_execute(build("mine", 4, 4), o, CAT))
        # 敵の建物は数えない
        o = obs(enemy_buildings=[{"id": 20, "type": "barracks", "x": 15, "y": 1, "hp": 200, "level": 1}])
        o["my_buildings"].pop()  # 自分の兵舎なし
        self.assertTrue(can_execute(build("barracks", 4, 4), o, CAT))

    def test_money(self):
        self.assertFalse(can_execute(build("tower", 3, 3), obs(money=99), CAT))
        self.assertTrue(can_execute(build("tower", 3, 3), obs(money=100), CAT))
        self.assertTrue(can_execute(build("wall", 3, 3), obs(money=15), CAT))
        self.assertFalse(can_execute(build("barracks", 4, 4), obs(money=119, my_buildings=obs()["my_buildings"][:1]), CAT))


class TestUpgrade(unittest.TestCase):
    def up(self, bid):
        return {"action": "upgrade", "building_id": bid}

    def test_own_building_only(self):
        self.assertTrue(can_execute(self.up(3), obs(), CAT))
        self.assertTrue(can_execute(self.up(1), obs(), CAT))
        self.assertFalse(can_execute(self.up(2), obs(), CAT))   # 敵の建物
        self.assertFalse(can_execute(self.up(99), obs(), CAT))  # 無い

    def test_max_level(self):
        o = obs()
        o["my_buildings"][1]["level"] = 3
        self.assertFalse(can_execute(self.up(3), o, CAT))
        o["my_buildings"][1]["level"] = 2
        self.assertTrue(can_execute(self.up(3), o, CAT))

    def test_money_per_level(self):
        # 兵舎: レベル1 → 2 は 100、レベル2 → 3 は 200
        self.assertFalse(can_execute(self.up(3), obs(money=99), CAT))
        self.assertTrue(can_execute(self.up(3), obs(money=100), CAT))
        o = obs(money=199)
        o["my_buildings"][1]["level"] = 2
        self.assertFalse(can_execute(self.up(3), o, CAT))
        o["money"] = 200
        self.assertTrue(can_execute(self.up(3), o, CAT))
        # タウンホール: レベル1 → 2 は 250
        self.assertFalse(can_execute(self.up(1), obs(money=249), CAT))
        self.assertTrue(can_execute(self.up(1), obs(money=250), CAT))


class TestTrain(unittest.TestCase):
    def test_needs_barracks(self):
        o = obs()
        o["my_buildings"].pop()
        self.assertFalse(can_execute(TRAIN, o, CAT))
        self.assertTrue(can_execute(TRAIN, obs(), CAT))

    def test_army_cap_counts_units_trained_and_training(self):
        units = [{"id": 10 + i, "type": "soldier", "x": 5, "y": 5, "hp": 90} for i in range(5)]
        queue = [{"unit": "archer", "remaining": 3}] * 3
        o = obs(my_units=units, trained=1, trained_units={"soldier": 1, "archer": 0}, training=queue)
        self.assertTrue(can_execute(TRAIN, o, CAT))  # 5 + 1 + 3 = 9 < 10
        o["trained_units"] = {"soldier": 1, "archer": 1}
        o["trained"] = 2
        self.assertFalse(can_execute(TRAIN, o, CAT))  # 10
        o["my_buildings"][0]["level"] = 2
        self.assertTrue(can_execute(TRAIN, o, CAT))  # 上限16

    def test_trained_total_falls_back_to_trained(self):
        units = [{"id": 10 + i, "type": "soldier", "x": 5, "y": 5, "hp": 90} for i in range(8)]
        o = obs(my_units=units, trained=2)
        del o["trained_units"]
        self.assertFalse(can_execute(TRAIN, o, CAT))
        o["trained"] = 1
        self.assertTrue(can_execute(TRAIN, o, CAT))

    def test_money(self):
        self.assertFalse(can_execute(TRAIN, obs(money=29), CAT))
        self.assertTrue(can_execute(TRAIN, obs(money=30), CAT))
        self.assertFalse(can_execute({"action": "train", "unit": "archer"}, obs(money=49), CAT))


class TestDeploy(unittest.TestCase):
    def test_needs_trained_of_that_type(self):
        self.assertTrue(can_execute(deploy("soldier", 5, 5), obs(), CAT))
        self.assertFalse(can_execute(deploy("archer", 5, 5), obs(), CAT))

    def test_falls_back_to_trained_total(self):
        o = obs(trained=0)
        del o["trained_units"]
        self.assertFalse(can_execute(deploy("archer", 5, 5), o, CAT))
        o["trained"] = 1
        self.assertTrue(can_execute(deploy("archer", 5, 5), o, CAT))

    def test_range(self):
        self.assertTrue(can_execute(deploy("soldier", 9, 0), obs(), CAT))
        for x, y in ((10, 5), (-1, 5), (5, 12), (5, -1)):
            self.assertFalse(can_execute(deploy("soldier", x, y), obs(), CAT), (x, y))
        self.assertFalse(can_execute(deploy("soldier", 9, 5), obs(player=1), CAT))
        self.assertTrue(can_execute(deploy("soldier", 10, 5), obs(player=1), CAT))

    def test_occupied(self):
        self.assertFalse(can_execute(deploy("soldier", 1, 6), obs(), CAT))  # タウンホール
        self.assertFalse(can_execute(deploy("soldier", 8, 2), obs(), CAT))  # 地形
        o = obs(my_units=[{"id": 9, "type": "soldier", "x": 5, "y": 5, "hp": 90}])
        self.assertTrue(can_execute(deploy("soldier", 5, 5), o, CAT))  # ユニットは使用中にしない


class TestMissingValuesDoNotBlock(unittest.TestCase):
    def test_empty_catalog(self):
        o = obs()
        self.assertTrue(can_execute(build("tower", 15, 3), o, {}))  # 範囲が分からない(盤面の内側)
        self.assertTrue(can_execute(build("barracks", 4, 4), o, {}))  # 上限が分からない
        self.assertTrue(can_execute(TRAIN, obs(money=0), {}))
        self.assertTrue(can_execute({"action": "upgrade", "building_id": 3}, obs(money=0), {}))
        self.assertTrue(can_execute(deploy("soldier", 15, 3), o, {}))
        # 観測から分かることは判定する
        self.assertFalse(can_execute(build("tower", 1, 6), o, {}))  # 使用中
        self.assertFalse(can_execute(build("tower", 30, 3), o, {}))  # 盤面の外

    def test_sparse_observation(self):
        bare = {"player": 0}
        self.assertTrue(can_execute(build("tower", 3, 3), bare, CAT))
        self.assertTrue(can_execute(TRAIN, bare, CAT))
        self.assertTrue(can_execute(deploy("soldier", 3, 3), bare, CAT))
        self.assertTrue(can_execute({"action": "upgrade", "building_id": 3}, bare, CAT))

    def test_partial_catalog(self):
        cat = copy.deepcopy(CAT)
        del cat["town_hall"]
        units = [{"id": 10 + i, "type": "soldier", "x": 5, "y": 5, "hp": 90} for i in range(30)]
        self.assertTrue(can_execute(TRAIN, obs(my_units=units), cat))  # 上限が分からない
        self.assertTrue(can_execute(build("barracks", 4, 4), obs(), cat))
        del cat["buildings"]
        self.assertTrue(can_execute(build("tower", 3, 3), obs(money=0), cat))

    def test_does_not_modify_inputs(self):
        o, cat = obs(), copy.deepcopy(CAT)
        o0, cat0 = copy.deepcopy(o), copy.deepcopy(cat)
        for a in (build("tower", 3, 3), TRAIN, deploy("soldier", 3, 3), {"action": "upgrade", "building_id": 3}):
            can_execute(a, o, cat)
        self.assertEqual(o, o0)
        self.assertEqual(cat, cat0)


if __name__ == "__main__":
    unittest.main()
