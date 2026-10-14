import copy
import json
import re
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import render
from play_console.games import get_game

from arena_interface import validate as v

SAMPLES = helpers.ROOT / "arena-interface" / "samples"
ASCII_BOARD = re.compile(r"^[ -~]*$")  # 半角の英数字・記号・空白だけ


def _catalog(game):
    spec = get_game(game)
    return spec.catalog(spec.make_scenario(spec.default_scenario))


def _sample(game):
    with open(SAMPLES / f"observation_{game}.json", encoding="utf-8") as f:
        return json.load(f)


def _bc_obs(player=0, my_units=(), enemy_units=()):
    obs = _sample("battlecats")
    obs.update(player=player, tick=15, money=120, income=10, my_base_hp=1000, enemy_base_hp=90,
               my_units=list(my_units), enemy_units=list(enemy_units))
    assert v.validate_observation(obs, "battlecats") == []
    return obs


def _lane(board):
    return next(line for line in board if line.startswith("|"))[1:-1]


class BattlecatsBoardTests(unittest.TestCase):
    def setUp(self):
        self.cat = _catalog("battlecats")

    def test_lane_has_50_columns_mapped_like_viewer(self):
        obs = _bc_obs(my_units=[{"id": 1, "type": "swordsman", "position": 45, "hp": 90}],
                      enemy_units=[{"id": 2, "type": "archer", "position": 100, "hp": 65}])
        lane = _lane(render.render_board("battlecats", obs, self.cat, 0))
        self.assertEqual(len(lane), 50)
        self.assertEqual(lane[int(45 * 50 / 101)], "S")
        self.assertEqual(lane[49], "a")
        self.assertEqual(lane.count("."), 48)

    def test_me_upper_enemy_lower_and_kinds(self):
        mine = [{"id": 1, "type": "swordsman", "position": 2, "hp": 90},
                {"id": 3, "type": "shield", "position": 20, "hp": 220},
                {"id": 5, "type": "archer", "position": 40, "hp": 65}]
        theirs = [{"id": 2, "type": "swordsman", "position": 98, "hp": 90},
                  {"id": 4, "type": "shield", "position": 80, "hp": 220},
                  {"id": 6, "type": "archer", "position": 60, "hp": 65}]
        lane = _lane(render.render_board("battlecats", _bc_obs(1, mine, theirs), self.cat, 1))
        col = lambda p: min(49, int(p * 50 / 101))  # noqa: E731
        self.assertEqual([lane[col(p)] for p in (2, 20, 40)], ["S", "D", "A"])
        self.assertEqual([lane[col(p)] for p in (98, 80, 60)], ["s", "d", "a"])

    def test_two_or_more_in_same_column_is_star(self):
        obs = _bc_obs(my_units=[{"id": 1, "type": "swordsman", "position": 30, "hp": 90},
                                {"id": 3, "type": "archer", "position": 30, "hp": 65}],
                      enemy_units=[{"id": 2, "type": "shield", "position": 70, "hp": 220},
                                   {"id": 4, "type": "shield", "position": 70, "hp": 220}])
        lane = _lane(render.render_board("battlecats", obs, self.cat, 0))
        self.assertEqual(lane[int(30 * 50 / 101)], "*")
        self.assertEqual(lane[int(70 * 50 / 101)], "*")
        # 自分1体と相手1体が同じ列でも *
        obs = _bc_obs(my_units=[{"id": 1, "type": "swordsman", "position": 50, "hp": 90}],
                      enemy_units=[{"id": 2, "type": "archer", "position": 50, "hp": 65}])
        self.assertEqual(_lane(render.render_board("battlecats", obs, self.cat, 0))[int(50 * 50 / 101)], "*")

    def test_bases_and_which_is_mine(self):
        for me, first, second in ((0, "先手基地(あなた)", "後手基地(相手)"), (1, "先手基地(相手)", "後手基地(あなた)")):
            text = render.render_turn("battlecats", _bc_obs(me), self.cat, me)
            self.assertIn(first, text)
            self.assertIn(second, text)
            self.assertLess(text.index(first), text.index(second))
            self.assertIn("左端", text)
            self.assertIn("右端", text)


def _cl_obs(player=0):
    obs = _sample("clash")
    obs.update(player=player, tick=20, money=140, income=10, trained=2, my_base_hp=300, enemy_base_hp=280)
    obs["my_buildings"] = [{"id": 1, "type": "town_hall", "x": 1, "y": 6, "hp": 300, "level": 1},
                           {"id": 3, "type": "tower", "x": 3, "y": 6, "hp": 150, "level": 2},
                           {"id": 5, "type": "mine", "x": 2, "y": 0, "hp": 100, "level": 1},
                           {"id": 7, "type": "wall", "x": 9, "y": 11, "hp": 60, "level": 1}]
    obs["enemy_buildings"] = [{"id": 2, "type": "town_hall", "x": 18, "y": 6, "hp": 280, "level": 1},
                              {"id": 4, "type": "tower", "x": 16, "y": 3, "hp": 150, "level": 1}]
    obs["my_units"] = [{"id": 8, "type": "soldier", "x": 12, "y": 4, "hp": 40},
                       {"id": 9, "type": "archer", "x": 15, "y": 3, "hp": 25}]
    obs["enemy_units"] = [{"id": 10, "type": "archer", "x": 5, "y": 9, "hp": 25},
                          {"id": 11, "type": "soldier", "x": 16, "y": 3, "hp": 40}]
    assert v.validate_observation(obs, "clash") == []
    return obs


class ClashBoardTests(unittest.TestCase):
    def setUp(self):
        self.cat = _catalog("clash")
        self.board = render.render_board("clash", _cl_obs(), self.cat, 0)

    def _cell(self, board, x, y):
        """目盛りを読んで (x, y) のマスの文字を返す(目盛りと座標の対応を確かめる)。"""
        tens, ones = board[0], board[1]
        col = next(i for i in range(len(ones))
                   if ones[i].isdigit() and int((tens[i].strip() or "0") + ones[i]) == x)
        row = next(r for r in board[2:] if r[:col].strip() and int(r[:col].split()[0]) == y)
        return row[col]

    def test_scales_match_coordinates(self):
        w, h = self.cat["map"]["width"], self.cat["map"]["height"]
        self.assertEqual(len(self.board), 2 + h)
        tens, ones = self.board[0], self.board[1]
        digits = [i for i, c in enumerate(ones) if c.isdigit()]
        self.assertEqual(len(digits), w)
        self.assertEqual([int((tens[i].strip() or "0") + ones[i]) for i in digits], list(range(w)))
        self.assertEqual([int(r.split()[0]) for r in self.board[2:]], list(range(h)))
        # 行の長さがそろっている(列がずれない)
        self.assertEqual(len({len(r) for r in self.board[2:]}), 1)

    def test_buildings_and_units(self):
        c = lambda x, y: self._cell(self.board, x, y)  # noqa: E731
        self.assertEqual((c(1, 6), c(3, 6), c(2, 0), c(9, 11)), ("H", "T", "M", "W"))
        self.assertEqual(c(18, 6), "h")
        self.assertEqual((c(12, 4), c(15, 3)), ("S", "A"))
        self.assertEqual(c(5, 9), "a")
        self.assertEqual(c(16, 3), "*")  # 相手の塔と相手の兵士が重なる

    def test_build_range_dots_and_commas(self):
        for me in (0, 1):
            obs = _cl_obs(me)
            obs["my_buildings"], obs["enemy_buildings"], obs["my_units"], obs["enemy_units"] = [], [], [], []
            board = render.render_board("clash", obs, self.cat, me)
            x0, x1 = self.cat["build_x_range"][me]
            for x in range(self.cat["map"]["width"]):
                for y in (0, 5, 11):
                    self.assertEqual(self._cell(board, x, y), "." if x0 <= x <= x1 else ",", (me, x, y))

    def test_unit_on_own_building_is_star(self):
        obs = _cl_obs()
        obs["my_units"].append({"id": 12, "type": "soldier", "x": 3, "y": 6, "hp": 40})
        self.assertEqual(self._cell(render.render_board("clash", obs, self.cat, 0), 3, 6), "*")


class TurnTextTests(unittest.TestCase):
    def test_battlecats_status_units_legend(self):
        cat = _catalog("battlecats")
        obs = _bc_obs(my_units=[{"id": 1, "type": "swordsman", "position": 45, "hp": 90}],
                      enemy_units=[{"id": 4, "type": "shield", "position": 93, "hp": 220}])
        text = render.render_turn("battlecats", obs, cat, 0)
        for s in ("tick 15 / 400", "あなた: 先手", "資金 120円", "収入 10/5tick",
                  "基地HP あなた 1000 / 相手 90",
                  "凡例", "大文字=あなた", "小文字=相手", "S=剣士", "D=盾兵", "A=弓兵", "*=2体以上",
                  "剣士#1 HP90 位置45", "盾兵#4 HP220 位置93"):
            self.assertIn(s, text)
        self.assertNotIn("建物", text)
        self.assertIn("あなた: 後手", render.render_turn("battlecats", _bc_obs(1), cat, 1))

    def test_clash_status_units_buildings_legend(self):
        cat = _catalog("clash")
        text = render.render_turn("clash", _cl_obs(), cat, 0)
        for s in ("tick 20 / 300", "資金 140円", "収入 10/5tick", "基地HP あなた 300 / 相手 280", "訓練済み 2体",
                  "H=タウンホール", "T=防衛塔", "M=鉱山", "W=壁", "S=兵士", "A=弓兵",
                  ".=あなたが建設できる空きマス", ",=それ以外",
                  "兵士#8 HP40 (12,4)", "弓兵#10 HP25 (5,9)",
                  "タウンホール#1 (1,6) HP300 Lv1", "防衛塔#3 (3,6) HP150 Lv2", "防衛塔#4 (16,3) HP150 Lv1"):
            self.assertIn(s, text)

    def test_empty_lists_say_none(self):
        cat = _catalog("battlecats")
        text = render.render_turn("battlecats", _bc_obs(), cat, 0)
        self.assertIn("あなた: なし", text)
        self.assertIn("相手: なし", text)

    def test_board_lines_are_ascii_and_in_turn_text(self):
        for game, obs in (("battlecats", _bc_obs(my_units=[{"id": 1, "type": "archer", "position": 3, "hp": 65}])),
                          ("clash", _cl_obs())):
            cat = _catalog(game)
            board = render.render_board(game, obs, cat, 0)
            self.assertTrue(board)
            for line in board:
                self.assertRegex(line, ASCII_BOARD)
            text = render.render_turn(game, obs, cat, 0)
            self.assertIn("\n".join(board), text)

    def test_uses_only_observation_and_catalog(self):
        # 観測とカタログを書き換えずに描く。同じ入力なら同じ出力
        for game, obs in (("battlecats", _bc_obs()), ("clash", _cl_obs())):
            cat = _catalog(game)
            before = (copy.deepcopy(obs), copy.deepcopy(cat))
            first = render.render_turn(game, obs, cat, 0)
            self.assertEqual((obs, cat), before)
            self.assertEqual(first, render.render_turn(game, obs, cat, 0))

    def test_samples_render(self):
        for game in ("battlecats", "clash"):
            obs = _sample(game)
            self.assertIn("tick", render.render_turn(game, obs, _catalog(game), obs["player"]))


if __name__ == "__main__":
    unittest.main()
