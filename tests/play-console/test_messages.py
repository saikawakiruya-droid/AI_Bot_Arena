import string
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import messages as m

from arena_interface import validate as v


def _fields(template):
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def _has_japanese(text):
    return any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in text)


class CatalogCoverageTests(unittest.TestCase):
    """カタログが契約の語彙をすべて網羅すること(4.4, 5.6, 9.1)。"""

    def test_unit_names_cover_contract(self):
        self.assertEqual(set(m.UNIT_NAMES), set(v.GAMES))
        for game in v.GAMES:
            self.assertEqual(set(m.UNIT_NAMES[game]), set(v.UNITS[game]), game)
        self.assertEqual(m.UNIT_NAMES["battlecats"],
                         {"swordsman": "剣士", "shield": "盾兵", "archer": "弓兵"})
        self.assertEqual(m.UNIT_NAMES["clash"], {"soldier": "兵士", "archer": "弓兵"})

    def test_building_names_cover_contract(self):
        self.assertEqual(set(m.BUILDING_NAMES), set(v.BUILDINGS))
        self.assertEqual(m.BUILDING_NAMES,
                         {"town_hall": "タウンホール", "tower": "防衛塔", "mine": "鉱山", "wall": "壁"})

    def test_action_text_covers_contract(self):
        self.assertEqual(set(m.ACTION_TEXT), set(v.GAMES))
        for game in v.GAMES:
            self.assertEqual(set(m.ACTION_TEXT[game]), set(v.ACTIONS[game]), game)
        self.assertEqual(m.ACTION_TEXT["battlecats"]["spawn"], "召喚")
        self.assertEqual(m.ACTION_TEXT["battlecats"]["upgrade_income"], "収入アップ")
        self.assertEqual(m.ACTION_TEXT["clash"]["build"], "建設")
        self.assertEqual(m.ACTION_TEXT["clash"]["upgrade"], "強化")
        self.assertEqual(m.ACTION_TEXT["clash"]["train"], "訓練")
        self.assertEqual(m.ACTION_TEXT["clash"]["deploy"], "出撃")
        for game in v.GAMES:
            self.assertEqual(m.ACTION_TEXT[game]["wait"], "待機")

    def test_reason_text_covers_contract(self):
        self.assertEqual(set(m.REASON_TEXT), set(v.INVALID_REASONS))
        # 値つきの補足は、無効理由の一部にだけある
        self.assertLessEqual(set(m.REASON_DETAIL), set(v.INVALID_REASONS))

    def test_event_text_covers_contract(self):
        self.assertEqual(set(m.EVENT_TEXT), set(v.GAMES))
        for game in v.GAMES:
            self.assertEqual(set(m.EVENT_TEXT[game]), set(v.EVENTS[game]) | set(v.COMMON_EVENTS), game)

    def test_all_texts_are_japanese(self):
        texts = [*m.BUILDING_NAMES.values(), *m.REASON_TEXT.values(), *m.REASON_DETAIL.values()]
        for game in v.GAMES:
            texts += [*m.UNIT_NAMES[game].values(), *m.ACTION_TEXT[game].values(), *m.EVENT_TEXT[game].values()]
        for t in texts:
            self.assertTrue(t and _has_japanese(t), t)

    def test_event_templates_use_only_known_fields(self):
        # テンプレートの名前つき引数は、イベントの項目か、要約で足す派生値だけ
        derived = {"unit_name", "building_name", "target_side", "target_name", "reason_text",
                   "winner_text", "count"}
        for game in v.GAMES:
            for kind, tpl in m.EVENT_TEXT[game].items():
                allowed = set(v.EVENTS[game].get(kind) or v.COMMON_EVENTS[kind]) | derived
                self.assertLessEqual(_fields(tpl), allowed, (game, kind, tpl))

    def test_side_label(self):
        self.assertEqual(m.side_label(0, 0), "あなた")
        self.assertEqual(m.side_label(1, 1), "あなた")
        self.assertEqual(m.side_label(1, 0), "相手")
        self.assertEqual(m.side_label(0, 1), "相手")


if __name__ == "__main__":
    unittest.main()
