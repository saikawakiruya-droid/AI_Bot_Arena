"""契約 0.3 の語彙(建物 barracks・無効理由 no_barracks / building_limit)の文言と盤面の記号(16.6)。

モックのカタログ(兵舎が無い)では、ヘルプ・凡例の出力は変わらない。
"""
import copy
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import messages as m
from play_console import render

import clash_mock
from arena_interface import validate as v

CL_CAT = clash_mock.catalog("basic")


def _real_like_cat():
    """本物のカタログの形(兵舎・タウンホールのレベルごとの上限)を、モックのカタログに足したもの。"""
    cat = copy.deepcopy(CL_CAT)
    cat["buildings"]["barracks"] = {"hp": 120, "cost": 100}
    limits1 = {"tower": 2, "mine": 2, "wall": 12, "barracks": 1}
    limits2 = {"tower": 3, "mine": 3, "wall": 20, "barracks": 2}
    cat["town_hall"] = {"levels": [{"hp": 300, "limits": limits1}, {"hp": 400, "limits": limits2}]}
    return cat


def _obs(th_level=1, buildings=()):
    return {"game": "clash", "tick": 0, "player": 0, "money": 200, "income": 5,
            "my_base_hp": 300, "enemy_base_hp": 300, "my_units": [], "enemy_units": [],
            "available_actions": ["build", "upgrade", "train", "deploy", "wait"],
            "map": {"width": 20, "height": 12},
            "my_buildings": [{"id": 1, "type": "town_hall", "x": 1, "y": 6, "hp": 300, "level": th_level},
                             *buildings],
            "enemy_buildings": [{"id": 2, "type": "town_hall", "x": 18, "y": 6, "hp": 300, "level": 1}],
            "trained": 0}


class TextTests(unittest.TestCase):
    def test_barracks_name(self):
        self.assertEqual(m.BUILDING_NAMES["barracks"], "兵舎")
        self.assertEqual(set(m.BUILDING_NAMES), set(v.BUILDINGS))

    def test_reason_sentences(self):
        self.assertEqual(m.REASON_TEXT["no_barracks"], "兵舎がありません")
        self.assertEqual(m.REASON_TEXT["building_limit"],
                         "この建物は今のタウンホールのレベルではこれ以上建てられません")
        text = m.describe_invalid("clash", "no_barracks", {"action": "train", "unit": "soldier"}, _obs(), CL_CAT, 200)
        self.assertEqual(text, "訓練できませんでした: 兵舎がありません")

    def test_building_limit_detail_when_known(self):
        act = {"action": "build", "building": "wall", "x": 3, "y": 3}
        text = m.describe_invalid("clash", "building_limit", act, _obs(), _real_like_cat(), 200)
        self.assertEqual(text, "建設できませんでした: この建物は今のタウンホールのレベルではこれ以上建てられません(上限 12)")
        text = m.describe_invalid("clash", "building_limit", dict(act, building="barracks"), _obs(2),
                                  _real_like_cat(), 200)
        self.assertTrue(text.endswith("(上限 2)"), text)

    def test_building_limit_without_values(self):
        act = {"action": "build", "building": "wall", "x": 3, "y": 3}
        plain = "建設できませんでした: この建物は今のタウンホールのレベルではこれ以上建てられません"
        for obs, cat in ((_obs(), CL_CAT), (None, _real_like_cat()), (_obs(5), _real_like_cat()),
                         (dict(_obs(), my_buildings=[]), _real_like_cat())):
            self.assertEqual(m.describe_invalid("clash", "building_limit", act, obs, cat, 200), plain)
        self.assertEqual(m.describe_invalid("clash", "building_limit", {"action": "wait"}, _obs(),
                                            _real_like_cat(), 200), "待機できませんでした: " + m.REASON_TEXT["building_limit"])


class HelpTests(unittest.TestCase):
    def test_mock_help_has_no_barracks(self):
        text = m.help_text("clash", CL_CAT, _obs())
        self.assertNotIn("barracks", text)
        self.assertNotIn("兵舎", text)

    def test_build_list_in_vocabulary_order(self):
        text = m.help_text("clash", _real_like_cat(), _obs())
        rows = [f"build {b} <x> <y>" for b in v.BUILDABLE]
        for r in rows:
            self.assertIn(r, text)
        self.assertEqual([text.index(r) for r in rows], sorted(text.index(r) for r in rows))
        self.assertIn("兵舎を建設(100円)", text)


class BoardTests(unittest.TestCase):
    def test_barracks_symbol(self):
        self.assertEqual(render.BUILDING_SYMBOLS["barracks"], "B")
        obs = _obs(buildings=[{"id": 5, "type": "barracks", "x": 4, "y": 2, "hp": 120, "level": 1}])
        obs["enemy_buildings"].append({"id": 6, "type": "barracks", "x": 15, "y": 3, "hp": 120, "level": 1})
        board = render.render_board("clash", obs, CL_CAT, 0)
        self.assertEqual(board[2 + 2][3 + 4], "B")  # 目盛りの幅(3文字)のあと
        self.assertEqual(board[2 + 3][3 + 15], "b")

    def test_legend(self):
        self.assertNotIn("B=", render.render_legend("clash"))
        self.assertNotIn("B=", render.render_legend("clash", CL_CAT))
        self.assertIn("W=壁 B=兵舎 S=兵士", render.render_legend("clash", _real_like_cat()))


if __name__ == "__main__":
    unittest.main()
