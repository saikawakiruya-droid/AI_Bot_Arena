"""2.2: ゲームごとの応答の形(JSON スキーマ)と、応答から契約の行動への整形・確認。"""
import json
import unittest

import helpers  # noqa: F401  読み込みパスの設定

from arena_interface.validate import ACTIONS, BUILDABLE, UNITS, validate_action
from llm_agent import schemas
from llm_agent.schemas import ACTION_FIELDS, action_schema, extract_reason, parse_action

GAMES = ("battlecats", "clash")


def _has_japanese(text):
    return any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in text)


class SchemaTests(unittest.TestCase):
    def test_battlecats_schema_matches_contract_vocabulary(self):
        s = action_schema("battlecats")
        self.assertEqual(s["type"], "object")
        self.assertIs(s["additionalProperties"], False)
        self.assertEqual(list(s["properties"]), ["action", "unit"])
        self.assertEqual(s["properties"]["action"], {"type": "string", "enum": list(ACTIONS["battlecats"])})
        self.assertEqual(s["properties"]["unit"], {"type": "string", "enum": list(UNITS["battlecats"])})

    def test_clash_schema_matches_contract_vocabulary(self):
        s = action_schema("clash")
        self.assertEqual(s["type"], "object")
        self.assertIs(s["additionalProperties"], False)
        self.assertEqual(list(s["properties"]), ["action", "building", "unit", "x", "y", "building_id"])
        p = s["properties"]
        self.assertEqual(p["action"]["enum"], list(ACTIONS["clash"]))
        self.assertEqual(p["building"]["enum"], list(BUILDABLE))
        self.assertEqual(p["unit"]["enum"], list(UNITS["clash"]))
        for k in ("x", "y", "building_id"):
            self.assertEqual(p[k], {"type": "integer"}, k)

    def test_all_properties_are_required(self):
        for game in GAMES:
            for with_reason in (False, True):
                s = action_schema(game, with_reason=with_reason)
                self.assertEqual(s["required"], list(s["properties"]), (game, with_reason))

    def test_reason_field_comes_first_when_requested(self):
        for game in GAMES:
            s = action_schema(game, with_reason=True)
            self.assertEqual(list(s["properties"])[0], "reason")
            self.assertEqual(s["properties"]["reason"], {"type": "string"})
            self.assertEqual(s["required"][0], "reason")
            self.assertNotIn("reason", action_schema(game)["properties"])

    def test_schema_is_json_serializable_and_fresh(self):
        s = action_schema("battlecats")
        json.dumps(s)
        s["properties"]["action"]["enum"].append("bogus")
        self.assertNotIn("bogus", action_schema("battlecats")["properties"]["action"]["enum"])

    def test_unknown_game_is_rejected(self):
        with self.assertRaises(ValueError) as cm:
            action_schema("chess")
        self.assertIn("chess", str(cm.exception))

    def test_action_fields_follow_contract_table(self):
        self.assertEqual(ACTION_FIELDS["battlecats"],
                         {"spawn": ("unit",), "upgrade_income": (), "wait": ()})
        self.assertEqual(ACTION_FIELDS["clash"],
                         {"build": ("building", "x", "y"), "upgrade": ("building_id",), "train": ("unit",),
                          "deploy": ("unit", "x", "y"), "wait": ()})
        for game in GAMES:
            self.assertEqual(tuple(ACTION_FIELDS[game]), ACTIONS[game])


class ParseActionTests(unittest.TestCase):
    def assertRejected(self, text, game, *needles):
        action, detail = parse_action(text, game)
        self.assertIsNone(action)
        self.assertIsInstance(detail, str)
        self.assertTrue(_has_japanese(detail), detail)
        for n in needles:
            self.assertIn(n, detail)
        return detail

    def test_keeps_only_fields_needed_by_the_action_battlecats(self):
        cases = [
            ({"action": "spawn", "unit": "archer"}, {"action": "spawn", "unit": "archer"}),
            ({"action": "upgrade_income", "unit": "archer"}, {"action": "upgrade_income"}),
            ({"action": "wait", "unit": "shield"}, {"action": "wait"}),
        ]
        for raw, expected in cases:
            action, detail = parse_action(json.dumps(raw), "battlecats")
            self.assertIsNone(detail)
            self.assertEqual(action, expected)
            self.assertEqual(validate_action(action, "battlecats"), [])

    def test_keeps_only_fields_needed_by_the_action_clash(self):
        full = {"building": "mine", "unit": "soldier", "x": 3, "y": 6, "building_id": 7}
        expected = {
            "build": {"action": "build", "building": "mine", "x": 3, "y": 6},
            "upgrade": {"action": "upgrade", "building_id": 7},
            "train": {"action": "train", "unit": "soldier"},
            "deploy": {"action": "deploy", "unit": "soldier", "x": 3, "y": 6},
            "wait": {"action": "wait"},
        }
        for name, exp in expected.items():
            action, detail = parse_action(json.dumps({"action": name, **full}), "clash")
            self.assertIsNone(detail, name)
            self.assertEqual(action, exp)

    def test_reason_field_is_not_part_of_the_action(self):
        text = json.dumps({"reason": "様子を見る", "action": "wait", "unit": "swordsman"}, ensure_ascii=False)
        self.assertEqual(parse_action(text, "battlecats"), ({"action": "wait"}, None))

    def test_unneeded_fields_may_have_any_value(self):
        text = json.dumps({"action": "upgrade", "building": "castle", "unit": 5, "x": "a", "y": None,
                           "building_id": 2})
        self.assertEqual(parse_action(text, "clash"), ({"action": "upgrade", "building_id": 2}, None))

    def test_state_dependent_actions_pass_when_well_formed(self):
        # 資金・範囲・クールタイム・建物の有無は見ない(エンジンが判定する)
        self.assertEqual(parse_action('{"action":"spawn","unit":"archer"}', "battlecats"),
                         ({"action": "spawn", "unit": "archer"}, None))
        self.assertEqual(parse_action('{"action":"build","building":"tower","x":999,"y":-5}', "clash"),
                         ({"action": "build", "building": "tower", "x": 999, "y": -5}, None))
        self.assertEqual(parse_action('{"action":"upgrade","building_id":12345}', "clash"),
                         ({"action": "upgrade", "building_id": 12345}, None))

    def test_surrounding_whitespace_is_allowed(self):
        self.assertEqual(parse_action('\n  {"action":"wait"}  \n', "battlecats"), ({"action": "wait"}, None))

    def test_rejects_non_json(self):
        self.assertRejected("spawn archer", "battlecats", "JSON")
        self.assertRejected("", "battlecats", "JSON")
        self.assertRejected('{"action": "spawn",', "battlecats", "JSON")

    def test_rejects_non_string_text(self):
        self.assertRejected(None, "battlecats")
        self.assertRejected(b'{"action":"wait"}', "battlecats")

    def test_rejects_non_object(self):
        for text in ('["spawn"]', '"wait"', "42", "null", "true"):
            self.assertRejected(text, "battlecats", "オブジェクト")

    def test_rejects_missing_or_unknown_action(self):
        self.assertRejected('{"unit":"archer"}', "battlecats", "action")
        d = self.assertRejected('{"action":"build","building":"tower","x":1,"y":1}', "battlecats", "build")
        for a in ACTIONS["battlecats"]:
            self.assertIn(a, d)    # 選べる値を含む
        self.assertRejected('{"action":"spawn","unit":"archer"}', "clash", "spawn")
        self.assertRejected('{"action":5}', "battlecats", "action")

    def test_rejects_wrong_types_and_vocabulary(self):
        d = self.assertRejected('{"action":"spawn","unit":"dragon"}', "battlecats", "unit")
        self.assertIn("swordsman", d)
        self.assertRejected('{"action":"spawn"}', "battlecats", "unit")
        self.assertRejected('{"action":"build","building":"town_hall","x":1,"y":1}', "clash", "building")
        self.assertRejected('{"action":"build","building":"tower","x":1.5,"y":1}', "clash", "x")
        self.assertRejected('{"action":"build","building":"tower","x":"1","y":1}', "clash", "x")
        self.assertRejected('{"action":"deploy","unit":"soldier","x":true,"y":1}', "clash", "x")
        self.assertRejected('{"action":"upgrade","building_id":"3"}', "clash", "building_id")
        self.assertRejected('{"action":"train","unit":"knight"}', "clash", "unit")

    def test_unknown_game_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_action('{"action":"wait"}', "chess")


class ExtractReasonTests(unittest.TestCase):
    def test_extracts_reason_text(self):
        text = json.dumps({"reason": "敵の弓兵が近い", "action": "wait"}, ensure_ascii=False)
        self.assertEqual(extract_reason(text), "敵の弓兵が近い")

    def test_reason_is_cut_to_80_characters(self):
        long = "あ" * 200
        r = extract_reason(json.dumps({"reason": long, "action": "wait"}, ensure_ascii=False))
        self.assertEqual(r, "あ" * 80)
        self.assertEqual(schemas.REASON_MAX_CHARS, 80)

    def test_missing_or_bad_reason_is_none(self):
        for text in ('{"action":"wait"}', '{"reason":5}', "not json", '["reason"]', None, '{"reason":"  "}'):
            self.assertIsNone(extract_reason(text), text)


if __name__ == "__main__":
    unittest.main()
