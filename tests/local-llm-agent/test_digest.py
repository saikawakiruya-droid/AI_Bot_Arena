"""2.3: 契約のイベントを自陣から見た日本語の1行にする要約。"""
import unittest

import helpers  # noqa: F401  読み込みパスの設定

from arena_interface.validate import (BUILDINGS, COMMON_EVENTS, EVENTS, INVALID_REASONS, UNITS,
                                      validate_event)
from llm_agent.digest import BUILDING_NAMES, REASON_NAMES, UNIT_NAMES, digest_event

# 契約の全イベントの種類の例(必須項目だけ。値は区別しやすいもの)
SAMPLES = {
    "battlecats": {
        "spawn": {"tick": 40, "event": "spawn", "player": 1, "unit": "shield", "id": 5},
        "upgrade_income": {"tick": 10, "event": "upgrade_income", "player": 1, "income": 15},
        "hit": {"tick": 35, "event": "hit", "player": 1, "target_player": 0, "unit": "swordsman",
                "target": "archer", "damage": 12},
        "base_hit": {"tick": 50, "event": "base_hit", "player": 1, "target_player": 0, "damage": 18, "hp": 982},
        "death": {"tick": 36, "event": "death", "player": 1, "unit": "archer"},
    },
    "clash": {
        "build": {"tick": 5, "event": "build", "player": 1, "building": "tower", "id": 4, "x": 3, "y": 6},
        "upgrade": {"tick": 8, "event": "upgrade", "player": 1, "id": 4, "level": 2},
        "train": {"tick": 9, "event": "train", "player": 1, "unit": "soldier"},
        "deploy": {"tick": 12, "event": "deploy", "player": 1, "unit": "archer", "id": 9, "x": 15, "y": 7},
        "hit": {"tick": 13, "event": "hit", "player": 1, "target_player": 0, "damage": 10, "target_id": 7},
        "destroyed": {"tick": 50, "event": "destroyed", "player": 1, "building": "mine", "id": 7},
        "death": {"tick": 14, "event": "death", "player": 1, "unit": "soldier"},
    },
}
COMMON = {
    "invalid_action": {"tick": 45, "event": "invalid_action", "player": 1, "reason": "insufficient_money"},
    "bot_error": {"tick": 20, "event": "bot_error", "player": 1, "error": "boom"},
    "match_end": {"tick": 60, "event": "match_end", "winner": 0, "ticks": 60},
}
NOT_DIGESTED = {"match_end"}


def _all_samples(game):
    return {**SAMPLES[game], **COMMON}


class CoverageTests(unittest.TestCase):
    def test_samples_cover_every_contract_event_and_are_valid(self):
        for game in ("battlecats", "clash"):
            kinds = set(EVENTS[game]) | set(COMMON_EVENTS)
            self.assertEqual(set(_all_samples(game)), kinds, game)
            for ev in _all_samples(game).values():
                self.assertEqual(validate_event(ev, game), [], ev)

    def test_every_event_gives_one_line_or_none(self):
        for game in ("battlecats", "clash"):
            for kind, ev in _all_samples(game).items():
                for me in (0, 1):
                    line = digest_event(ev, game, me)
                    if kind in NOT_DIGESTED:
                        self.assertIsNone(line, kind)
                        continue
                    self.assertIsInstance(line, str, kind)
                    self.assertTrue(line.startswith(f"t{ev['tick']} "), line)
                    self.assertNotIn("\n", line)
                    self.assertLessEqual(len(line), 120, line)

    def test_vocabulary_has_japanese_names(self):
        for game in ("battlecats", "clash"):
            self.assertEqual(set(UNIT_NAMES[game]), set(UNITS[game]), game)
        self.assertEqual(set(BUILDING_NAMES), set(BUILDINGS))
        self.assertEqual(set(REASON_NAMES), set(INVALID_REASONS))
        for table in (*UNIT_NAMES.values(), BUILDING_NAMES, REASON_NAMES):
            for key, name in table.items():
                self.assertNotEqual(key, name)
                self.assertFalse(any(c.isascii() and c.isalpha() for c in name), name)


class SideTests(unittest.TestCase):
    def test_sides_swap_with_seat(self):
        ev = SAMPLES["battlecats"]["spawn"]
        self.assertIn("敵", digest_event(ev, "battlecats", 0))
        self.assertNotIn("味方", digest_event(ev, "battlecats", 0))
        self.assertIn("味方", digest_event(ev, "battlecats", 1))
        self.assertNotIn("敵", digest_event(ev, "battlecats", 1))

    def test_hit_names_attacker_and_target_sides(self):
        ev = SAMPLES["battlecats"]["hit"]
        self.assertEqual(digest_event(ev, "battlecats", 0), "t35 敵の剣士が味方の弓兵に12ダメージ")
        self.assertEqual(digest_event(ev, "battlecats", 1), "t35 味方の剣士が敵の弓兵に12ダメージ")

    def test_death_side_is_the_owner_of_the_unit(self):
        ev = SAMPLES["battlecats"]["death"]
        self.assertEqual(digest_event(ev, "battlecats", 1), "t36 味方の弓兵が倒された")
        self.assertEqual(digest_event(ev, "battlecats", 0), "t36 敵の弓兵が倒された")

    def test_destroyed_building_belongs_to_the_other_side(self):
        ev = SAMPLES["clash"]["destroyed"]
        self.assertEqual(digest_event(ev, "clash", 1), "t50 味方が敵の鉱山(id7)を破壊")
        self.assertEqual(digest_event(ev, "clash", 0), "t50 敵が味方の鉱山(id7)を破壊")

    def test_destroyed_uses_owner_field_when_present(self):
        ev = dict(SAMPLES["clash"]["destroyed"], owner=0)
        self.assertEqual(digest_event(ev, "clash", 0), "t50 敵が味方の鉱山(id7)を破壊")

    def test_invalid_action_side(self):
        ev = COMMON["invalid_action"]
        self.assertEqual(digest_event(ev, "battlecats", 1), "t45 味方の行動が無効: 資金不足")
        self.assertEqual(digest_event(ev, "battlecats", 0), "t45 敵の行動が無効: 資金不足")


class TextTests(unittest.TestCase):
    def test_battlecats_lines(self):
        s = SAMPLES["battlecats"]
        self.assertEqual(digest_event(s["spawn"], "battlecats", 0), "t40 敵が盾兵を召喚(id5)")
        self.assertEqual(digest_event(s["upgrade_income"], "battlecats", 1), "t10 味方が収入アップ(収入 15)")
        self.assertEqual(digest_event(s["base_hit"], "battlecats", 0),
                         "t50 敵のユニットが味方の基地に18ダメージ(基地HP 982)")

    def test_clash_lines(self):
        s = SAMPLES["clash"]
        self.assertEqual(digest_event(s["build"], "clash", 1), "t5 味方が防衛塔(id4)を(3,6)に建設")
        self.assertEqual(digest_event(s["upgrade"], "clash", 0), "t8 敵が建物(id4)をレベル2に強化")
        self.assertEqual(digest_event(s["train"], "clash", 0), "t9 敵が兵士を訓練")
        self.assertEqual(digest_event(s["deploy"], "clash", 0), "t12 敵が弓兵(id9)を(15,7)に出撃")
        self.assertEqual(digest_event(s["hit"], "clash", 0), "t13 敵が味方のid7に10ダメージ")
        self.assertEqual(digest_event(s["death"], "clash", 1), "t14 味方の兵士が倒された")

    def test_optional_fields_add_detail_when_present(self):
        ev = dict(SAMPLES["battlecats"]["hit"], id=3, target_id=8)
        self.assertEqual(digest_event(ev, "battlecats", 1), "t35 味方の剣士(id3)が敵の弓兵(id8)に12ダメージ")
        ev = dict(SAMPLES["battlecats"]["base_hit"], id=3)
        self.assertEqual(digest_event(ev, "battlecats", 0), "t50 敵のユニット(id3)が味方の基地に18ダメージ(基地HP 982)")
        ev = dict(SAMPLES["battlecats"]["death"], id=6)
        self.assertEqual(digest_event(ev, "battlecats", 0), "t36 敵の弓兵(id6)が倒された")
        ev = dict(SAMPLES["clash"]["upgrade"], building="wall")
        self.assertEqual(digest_event(ev, "clash", 0), "t8 敵が壁(id4)をレベル2に強化")
        ev = dict(SAMPLES["clash"]["hit"], id=9, attacker="unit", unit="soldier", target="building")
        self.assertEqual(digest_event(ev, "clash", 0), "t13 敵の兵士(id9)が味方の建物(id7)に10ダメージ")
        ev = dict(SAMPLES["clash"]["hit"], id=3, attacker="building", building="tower", target="unit")
        self.assertEqual(digest_event(ev, "clash", 1), "t13 味方の防衛塔(id3)が敵のユニット(id7)に10ダメージ")

    def test_all_reasons_use_japanese_names(self):
        for reason in INVALID_REASONS:
            ev = dict(COMMON["invalid_action"], reason=reason)
            line = digest_event(ev, "clash", 1)
            self.assertIn(REASON_NAMES[reason], line)
            self.assertNotIn(reason, line)

    def test_all_units_and_buildings_use_japanese_names(self):
        for unit in UNITS["battlecats"]:
            line = digest_event(dict(SAMPLES["battlecats"]["spawn"], unit=unit), "battlecats", 0)
            self.assertIn(UNIT_NAMES["battlecats"][unit], line)
        for unit in UNITS["clash"]:
            line = digest_event(dict(SAMPLES["clash"]["train"], unit=unit), "clash", 0)
            self.assertIn(UNIT_NAMES["clash"][unit], line)
        for b in BUILDINGS:
            line = digest_event(dict(SAMPLES["clash"]["destroyed"], building=b), "clash", 0)
            self.assertIn(BUILDING_NAMES[b], line)

    def test_values_are_copied_as_is(self):
        ev = dict(SAMPLES["battlecats"]["base_hit"], damage=7, hp=-3)
        self.assertIn("7ダメージ", digest_event(ev, "battlecats", 0))
        self.assertIn("基地HP -3", digest_event(ev, "battlecats", 0))
        ev = dict(SAMPLES["clash"]["deploy"], x=0, y=11)
        self.assertIn("(0,11)", digest_event(ev, "clash", 0))

    def test_bot_error_includes_error_on_one_line(self):
        line = digest_event(dict(COMMON["bot_error"], error="a\nb"), "battlecats", 1)
        self.assertEqual(line, "t20 味方のボットがエラーで待機(a b)")
        long = digest_event(dict(COMMON["bot_error"], error="x" * 300), "battlecats", 1)
        self.assertLessEqual(len(long), 120)

    def test_unknown_words_are_kept_as_is(self):
        self.assertEqual(digest_event(dict(SAMPLES["battlecats"]["spawn"], unit="dragon"), "battlecats", 0),
                         "t40 敵がdragonを召喚(id5)")
        self.assertEqual(digest_event(dict(COMMON["invalid_action"], reason="weird"), "clash", 1),
                         "t45 味方の行動が無効: weird")
        self.assertEqual(digest_event(dict(SAMPLES["clash"]["destroyed"], building="castle"), "clash", 1),
                         "t50 味方が敵のcastle(id7)を破壊")
        self.assertEqual(digest_event({"tick": 3, "event": "meteor", "player": 0}, "battlecats", 0),
                         "t3 meteor")


if __name__ == "__main__":
    unittest.main()
