"""日本語ルール文と契約のルールJSONの変換のテスト(要件 10.1〜10.6、設計 RuleJa)。"""
import inspect
import json
import unittest

import helpers  # sys.path の設定

from arena_interface import SCHEMA_VERSION  # noqa: E402
from arena_interface.validate import RULE_OPS, RULE_VARS, UNITS, validate_rule_bot  # noqa: E402
from battlecats_bots import RuleTextError, parse_rules_ja, render_rules_ja  # noqa: E402
from battlecats_bots import rule_ja  # noqa: E402


def one(line):
    doc = parse_rules_ja(line)
    assert len(doc["rules"]) == 1, doc
    return doc["rules"][0]


def cond(var, op, value):
    return {"var": var, "op": op, "value": value}


class TestVocabulary(unittest.TestCase):
    VARS = {"資金": "money", "収入": "income", "tick": "tick", "経過tick": "tick",
            "自分の基地HP": "my_base_hp", "敵の基地HP": "enemy_base_hp",
            "自分のユニット数": "my_unit_count", "味方の数": "my_unit_count",
            "敵の数": "enemy_count", "敵ユニット数": "enemy_count"}
    OPS = {"以上": ">=", "より多い": ">", "以下": "<=", "未満": "<", "と同じ": "==", "と違う": "!="}
    ACTS = {"剣士を召喚": {"action": "spawn", "unit": "swordsman"},
            "盾兵を召喚": {"action": "spawn", "unit": "shield"},
            "弓兵を召喚": {"action": "spawn", "unit": "archer"},
            "収入アップ": {"action": "upgrade_income"}, "資金強化": {"action": "upgrade_income"},
            "待機": {"action": "wait"}}

    def test_every_variable_and_alias(self):
        for ja, v in self.VARS.items():
            self.assertEqual(one(f"{ja}が3以上なら待機")["when"], {"all": [cond(v, ">=", 3)]}, ja)

    def test_every_operator(self):
        for ja, op in self.OPS.items():
            self.assertEqual(one(f"資金が100{ja}なら待機")["when"], {"all": [cond("money", op, 100)]}, ja)

    def test_every_action_and_alias(self):
        for ja, act in self.ACTS.items():
            self.assertEqual(one(f"常になら{ja}")["do"], act, ja)

    def test_vocabulary_covers_contract(self):
        self.assertEqual({v for v, _ in rule_ja.VARIABLES}, set(RULE_VARS))
        self.assertEqual({v for v, _ in rule_ja.OPERATORS}, set(RULE_OPS))
        units = {a.get("unit") for a, _ in rule_ja.ACTIONS if a["action"] == "spawn"}
        self.assertEqual(units, set(UNITS["battlecats"]))


class TestParse(unittest.TestCase):
    def test_document_shape_and_contract(self):
        doc = parse_rules_ja("資金が50以上なら剣士を召喚\n常になら待機\n")
        self.assertEqual(doc, {"schema_version": SCHEMA_VERSION, "game": "battlecats", "rules": [
            {"when": {"all": [cond("money", ">=", 50)]}, "do": {"action": "spawn", "unit": "swordsman"}},
            {"when": "always", "do": {"action": "wait"}}]})
        self.assertEqual(validate_rule_bot(doc), [])

    def test_and_joins_conditions(self):
        r = one("敵の数が2以上かつ資金が150以上かつtickが10未満なら弓兵を召喚")
        self.assertEqual(r["when"], {"all": [cond("enemy_count", ">=", 2), cond("money", ">=", 150), cond("tick", "<", 10)]})

    def test_units_after_numbers(self):
        self.assertEqual(one("敵の数が2体以上なら待機")["when"]["all"][0]["value"], 2)
        self.assertEqual(one("資金が200円以上なら待機")["when"]["all"][0]["value"], 200)

    def test_full_width_digits(self):
        self.assertEqual(one("資金が１５０以上なら待機")["when"]["all"][0]["value"], 150)
        self.assertEqual(one("敵の数が０体と同じなら待機")["when"]["all"][0], cond("enemy_count", "==", 0))

    def test_blank_comment_and_surrounding_spaces_ignored(self):
        doc = parse_rules_ja("# コメント\n\n   \n  資金が50以上なら剣士を召喚  \r\n   # 字下げしたコメント\n")
        self.assertEqual(len(doc["rules"]), 1)

    def test_empty_text_gives_no_rules(self):
        self.assertEqual(parse_rules_ja("")["rules"], [])

    def test_order_kept(self):
        doc = parse_rules_ja("常になら待機\n常になら収入アップ")
        self.assertEqual([r["do"]["action"] for r in doc["rules"]], ["wait", "upgrade_income"])


class TestReject(unittest.TestCase):
    def issues(self, text):
        with self.assertRaises(RuleTextError) as cm:
            parse_rules_ja(text)
        return cm.exception

    def test_unknown_variable(self):
        e = self.issues("体力が3以上なら待機")
        (i,) = e.issues
        self.assertEqual((i.line_no, i.kind, i.term), (1, "variable", "体力"))
        self.assertIn("資金", i.allowed)
        self.assertIn("敵ユニット数", i.allowed)
        msg = i.message()
        for s in ("1行目", "体力", "資金", "敵の基地HP"):
            self.assertIn(s, msg)

    def test_unknown_operator(self):
        (i,) = self.issues("資金が3くらいなら待機").issues
        self.assertEqual((i.kind, i.term), ("operator", "くらい"))
        self.assertEqual(set(i.allowed), {"以上", "より多い", "以下", "未満", "と同じ", "と違う"})

    def test_unknown_action(self):
        (i,) = self.issues("常になら突撃").issues
        self.assertEqual((i.kind, i.term), ("action", "突撃"))
        self.assertIn("剣士を召喚", i.allowed)
        self.assertIn("資金強化", i.allowed)

    def test_non_numbers(self):
        for text, term in (("資金がたくさん以上なら待機", "たくさん"), ("資金が-5以上なら待機", "-5"),
                           ("資金が1.5以上なら待機", "1.5"), ("資金が以上なら待機", "")):
            (i,) = self.issues(text).issues
            self.assertEqual((i.kind, i.term), ("number", term), text)

    def test_missing_nara_is_syntax(self):
        (i,) = self.issues("資金が50以上で剣士を召喚").issues
        self.assertEqual(i.kind, "syntax")
        self.assertIn("なら", i.message())

    def test_condition_without_ga_is_syntax(self):
        (i,) = self.issues("資金50以上なら待機").issues
        self.assertEqual(i.kind, "syntax")

    def test_all_issues_collected_with_line_numbers_and_no_json(self):
        text = "# c\n資金が50以上なら剣士を召喚\n体力が3以上かつ資金がたくさん以上なら突撃\n\n待機する\n"
        e = self.issues(text)
        got = [(i.line_no, i.kind, i.term) for i in e.issues]
        self.assertEqual(got, [(3, "variable", "体力"), (3, "number", "たくさん"), (3, "action", "突撃"), (5, "syntax", "待機する")])
        s = str(e)
        for part in ("3行目", "5行目", "体力", "たくさん", "突撃"):
            self.assertIn(part, s)
        self.assertEqual(e.issues[0].line, "体力が3以上かつ資金がたくさん以上なら突撃")

    def test_no_eval_used(self):
        src = inspect.getsource(rule_ja)
        self.assertNotIn("eval(", src)
        self.assertNotIn("exec(", src)


class TestRender(unittest.TestCase):
    TEXT = ("敵の数が2体以上かつ資金が150以上なら弓兵を召喚\n資金が200以上なら資金強化\n"
            "味方の数が5未満なら盾兵を召喚\n経過tickが30より多いかつ敵の基地HPが500以下なら剣士を召喚\n"
            "自分の基地HPが１００と違うかつ収入が10と同じなら待機\n常になら待機\n")

    def test_round_trip(self):
        doc = parse_rules_ja(self.TEXT)
        self.assertEqual(parse_rules_ja(render_rules_ja(doc)), doc)

    def test_render_uses_canonical_forms(self):
        text = render_rules_ja(parse_rules_ja("味方の数が2体以上かつ経過tickが3未満なら資金強化\n常になら待機"))
        self.assertEqual(text, "自分のユニット数が2以上かつtickが3未満なら収入アップ\n常になら待機\n")

    def test_render_contract_sample_round_trips(self):
        doc = json.loads((helpers.ROOT / "arena-interface/samples/rule_bot_battlecats.json").read_text(encoding="utf-8"))
        # ルール文は版を持たないので、変換し直した JSON は現行の版になる(古い版のサンプルも読める)
        plain = {"schema_version": SCHEMA_VERSION, "game": doc["game"],
                 "rules": [{"when": r["when"], "do": r["do"]} for r in doc["rules"]]}
        self.assertEqual(parse_rules_ja(render_rules_ja(doc)), plain)

    def test_render_rejects_non_contract_docs(self):
        good = parse_rules_ja("常になら待機")
        bad = [None, {}, dict(good, game="clash"), dict(good, rules=[{"when": "always"}]),
               dict(good, rules=[{"when": {"all": [cond("money", ">=", 1.5)]}, "do": {"action": "wait"}}]),
               dict(good, rules=[{"when": {"all": [cond("money", ">=", -1)]}, "do": {"action": "wait"}}])]
        for d in bad:
            with self.assertRaises(ValueError, msg=d):
                render_rules_ja(d)


if __name__ == "__main__":
    unittest.main()
