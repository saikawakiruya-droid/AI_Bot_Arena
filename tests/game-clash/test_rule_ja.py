"""クラクラ型の日本語ルール文と契約のルールJSONの変換のテスト(要件 14.1〜14.6、設計 RuleJa)。"""
import inspect
import json
import unittest

import helpers  # sys.path の設定

from arena_interface import SCHEMA_VERSION  # noqa: E402
from arena_interface.validate import BUILDABLE, RULE_OPS, RULE_VARS, UNITS, validate_rule_bot  # noqa: E402
from clash_bots import RuleTextError, RuleTextIssue, parse_rules_ja, render_rules_ja  # noqa: E402
from clash_bots import rule_ja  # noqa: E402


def one(line):
    doc = parse_rules_ja(line)
    assert len(doc["rules"]) == 1, doc
    return doc["rules"][0]


def cond(var, op, value):
    return {"var": var, "op": op, "value": value}


class TestVocabulary(unittest.TestCase):
    VARS = {"資金": "money", "収入": "income", "tick": "tick", "経過tick": "tick",
            "自分の基地HP": "my_base_hp", "自分のタウンホールHP": "my_base_hp",
            "敵の基地HP": "enemy_base_hp", "敵のタウンホールHP": "enemy_base_hp",
            "自分のユニット数": "my_unit_count", "味方の数": "my_unit_count",
            "敵の数": "enemy_count", "敵ユニット数": "enemy_count"}
    OPS = {"以上": ">=", "より多い": ">", "以下": "<=", "未満": "<", "と同じ": "==", "と違う": "!="}
    BUILD = {"防衛塔": "tower", "鉱山": "mine", "壁": "wall", "兵舎": "barracks"}
    UNIT = {"兵士": "soldier", "弓兵": "archer"}

    def test_every_variable_and_alias(self):
        for ja, v in self.VARS.items():
            self.assertEqual(one(f"{ja}が3以上なら待機")["when"], {"all": [cond(v, ">=", 3)]}, ja)

    def test_every_operator(self):
        for ja, op in self.OPS.items():
            self.assertEqual(one(f"資金が100{ja}なら待機")["when"], {"all": [cond("money", op, 100)]}, ja)

    def test_every_build_including_barracks(self):
        for ja, b in self.BUILD.items():
            self.assertEqual(one(f"常になら(2,3)に{ja}を建設")["do"],
                             {"action": "build", "building": b, "x": 2, "y": 3}, ja)

    def test_every_train_and_deploy(self):
        for ja, u in self.UNIT.items():
            self.assertEqual(one(f"常になら{ja}を訓練")["do"], {"action": "train", "unit": u})
            self.assertEqual(one(f"常になら(4,5)に{ja}を出撃")["do"],
                             {"action": "deploy", "unit": u, "x": 4, "y": 5})

    def test_wait(self):
        self.assertEqual(one("常になら待機")["do"], {"action": "wait"})

    def test_vocabulary_covers_contract(self):
        self.assertEqual({v for v, _ in rule_ja.VARIABLES}, set(RULE_VARS))
        self.assertEqual({o for o, _ in rule_ja.OPERATORS}, set(RULE_OPS))
        acts = [a for a, _ in rule_ja.ACTIONS] + [a for a, _ in rule_ja.COORD_ACTIONS]
        self.assertEqual({a["building"] for a in acts if a["action"] == "build"}, set(BUILDABLE))
        self.assertEqual({a["unit"] for a in acts if a["action"] == "train"}, set(UNITS["clash"]))
        self.assertEqual({a["unit"] for a in acts if a["action"] == "deploy"}, set(UNITS["clash"]))
        self.assertNotIn("upgrade", {a["action"] for a in acts})


class TestParse(unittest.TestCase):
    def test_document_shape_and_contract(self):
        doc = parse_rules_ja("資金が120以上なら(3,6)に兵舎を建設\n常になら待機\n")
        self.assertEqual(doc, {"schema_version": SCHEMA_VERSION, "game": "clash", "rules": [
            {"when": {"all": [cond("money", ">=", 120)]},
             "do": {"action": "build", "building": "barracks", "x": 3, "y": 6}},
            {"when": "always", "do": {"action": "wait"}}]})
        self.assertEqual(validate_rule_bot(doc), [])

    def test_coordinate_brackets_and_separators(self):
        want = {"action": "deploy", "unit": "soldier", "x": 12, "y": 3}
        for c in ("(12,3)", "(12,3)", "(12、3)", "(12,3)", "(１２,３)", "( 12 , 3 )", "(１２、３)"):
            self.assertEqual(one(f"常になら{c}に兵士を出撃")["do"], want, c)

    def test_and_joins_conditions(self):
        r = one("敵の数が2以上かつ資金が150以上かつtickが10未満なら弓兵を訓練")
        self.assertEqual(r["when"], {"all": [cond("enemy_count", ">=", 2), cond("money", ">=", 150), cond("tick", "<", 10)]})

    def test_units_after_numbers(self):
        self.assertEqual(one("敵の数が2体以上なら待機")["when"]["all"][0]["value"], 2)
        self.assertEqual(one("資金が200円以上なら待機")["when"]["all"][0]["value"], 200)

    def test_full_width_digits(self):
        self.assertEqual(one("資金が１５０以上なら待機")["when"]["all"][0]["value"], 150)
        self.assertEqual(one("敵の数が０体と同じなら待機")["when"]["all"][0], cond("enemy_count", "==", 0))

    def test_blank_comment_and_surrounding_spaces_ignored(self):
        doc = parse_rules_ja("# コメント\n\n   \n  資金が50以上なら兵士を訓練  \r\n   # 字下げしたコメント\n")
        self.assertEqual(len(doc["rules"]), 1)

    def test_empty_text_gives_no_rules(self):
        self.assertEqual(parse_rules_ja("")["rules"], [])

    def test_order_kept(self):
        doc = parse_rules_ja("常になら待機\n常になら兵士を訓練\n常になら(0,0)に壁を建設")
        self.assertEqual([r["do"]["action"] for r in doc["rules"]], ["wait", "train", "build"])

    def test_coordinates_are_written_as_given(self):
        """座標は先手(左側)から見たもの。変換では反転しない(反転はルール型ボットが後手で行う)。"""
        self.assertEqual(one("常になら(17,4)に鉱山を建設")["do"]["x"], 17)


class TestReject(unittest.TestCase):
    def issues(self, text):
        with self.assertRaises(RuleTextError) as cm:
            parse_rules_ja(text)
        return cm.exception

    def test_error_types(self):
        self.assertTrue(issubclass(RuleTextError, ValueError))
        (i,) = self.issues("体力が3以上なら待機").issues
        self.assertIsInstance(i, RuleTextIssue)

    def test_unknown_variable(self):
        (i,) = self.issues("体力が3以上なら待機").issues
        self.assertEqual((i.line_no, i.kind, i.term), (1, "variable", "体力"))
        self.assertIn("資金", i.allowed)
        self.assertIn("敵のタウンホールHP", i.allowed)
        for s in ("1行目", "体力", "資金", "敵の基地HP"):
            self.assertIn(s, i.message())

    def test_unknown_operator(self):
        (i,) = self.issues("資金が3くらいなら待機").issues
        self.assertEqual((i.kind, i.term), ("operator", "くらい"))
        self.assertEqual(set(i.allowed), {"以上", "より多い", "以下", "未満", "と同じ", "と違う"})

    def test_unknown_action(self):
        for text, term in (("常になら突撃", "突撃"), ("常になら(1,2)に城を建設", "(1,2)に城を建設"),
                           ("常になら(1,2)に兵士を訓練", "(1,2)に兵士を訓練")):
            (i,) = self.issues(text).issues
            self.assertEqual((i.kind, i.term), ("action", term), text)
            self.assertIn("(x,y)に兵舎を建設", i.allowed)
            self.assertIn("兵士を訓練", i.allowed)
            self.assertIn("(x,y)に弓兵を出撃", i.allowed)
            self.assertIn("待機", i.allowed)

    def test_upgrade_is_not_in_vocabulary(self):
        (i,) = self.issues("常になら防衛塔を強化").issues
        self.assertEqual(i.kind, "action")

    def test_bad_coordinates(self):
        for c in ("(-1,2)", "(1,−2)", "(a,2)", "(1.5,2)", "(1,2", "1,2", "(1,2,3)", "(1)", "(,2)", "[1,2]"):
            (i,) = self.issues(f"常になら{c}に壁を建設").issues
            self.assertEqual((i.kind, i.term), ("coordinate", c), c)
            self.assertIn("座標", i.message())

    def test_coordinate_action_without_coordinates(self):
        (i,) = self.issues("常になら防衛塔を建設").issues
        self.assertEqual(i.kind, "coordinate")

    def test_non_numbers(self):
        for text, term in (("資金がたくさん以上なら待機", "たくさん"), ("資金が-5以上なら待機", "-5"),
                           ("資金が1.5以上なら待機", "1.5"), ("資金が以上なら待機", "")):
            (i,) = self.issues(text).issues
            self.assertEqual((i.kind, i.term), ("number", term), text)

    def test_missing_nara_is_syntax(self):
        (i,) = self.issues("資金が50以上で兵士を訓練").issues
        self.assertEqual(i.kind, "syntax")
        self.assertIn("なら", i.message())

    def test_condition_without_ga_is_syntax(self):
        (i,) = self.issues("資金50以上なら待機").issues
        self.assertEqual(i.kind, "syntax")

    def test_all_issues_collected_with_line_numbers_and_no_json(self):
        text = "# c\n資金が50以上なら兵士を訓練\n体力が3以上かつ資金がたくさん以上なら突撃\n\n待機する\n常になら(x,1)に壁を建設\n"
        e = self.issues(text)
        got = [(i.line_no, i.kind, i.term) for i in e.issues]
        self.assertEqual(got, [(3, "variable", "体力"), (3, "number", "たくさん"), (3, "action", "突撃"),
                               (5, "syntax", "待機する"), (6, "coordinate", "(x,1)")])
        s = str(e)
        for part in ("3行目", "5行目", "6行目", "体力", "たくさん", "突撃", "(x,1)"):
            self.assertIn(part, s)
        self.assertEqual(e.issues[0].line, "体力が3以上かつ資金がたくさん以上なら突撃")

    def test_no_eval_used(self):
        src = inspect.getsource(rule_ja)
        self.assertNotIn("eval(", src)
        self.assertNotIn("exec(", src)


class TestRender(unittest.TestCase):
    TEXT = ("敵の数が2体以上かつ資金が150以上なら(３、４)に防衛塔を建設\n資金が200以上なら(1,1)に鉱山を建設\n"
            "味方の数が5未満なら弓兵を訓練\n経過tickが30より多いかつ敵のタウンホールHPが500以下なら(9,0)に兵士を出撃\n"
            "自分の基地HPが１００と違うかつ収入が10と同じなら(0,11)に壁を建設\n常になら(2,2)に兵舎を建設\n"
            "常になら兵士を訓練\n常になら(5,5)に弓兵を出撃\n常になら待機\n")

    def test_round_trip(self):
        doc = parse_rules_ja(self.TEXT)
        self.assertEqual(parse_rules_ja(render_rules_ja(doc)), doc)

    def test_render_uses_canonical_forms(self):
        text = render_rules_ja(parse_rules_ja("味方の数が2体以上かつ経過tickが3未満なら(１、２)に兵舎を建設\n常になら待機"))
        self.assertEqual(text, "自分のユニット数が2以上かつtickが3未満なら(1,2)に兵舎を建設\n常になら待機\n")

    def test_render_contract_sample_round_trips(self):
        doc = json.loads((helpers.ROOT / "arena-interface/samples/rule_bot_clash.json").read_text(encoding="utf-8"))
        plain = {"schema_version": SCHEMA_VERSION, "game": doc["game"],
                 "rules": [{"when": r["when"], "do": r["do"]} for r in doc["rules"]]}
        self.assertEqual(parse_rules_ja(render_rules_ja(doc)), plain)

    def test_render_rejects_upgrade(self):
        doc = parse_rules_ja("常になら待機")
        doc["rules"].append({"when": "always", "do": {"action": "upgrade", "building_id": 1}})
        self.assertEqual(validate_rule_bot(doc), [])
        with self.assertRaises(ValueError):
            render_rules_ja(doc)

    def test_render_rejects_non_contract_docs(self):
        good = parse_rules_ja("常になら待機")
        bad = [None, {}, dict(good, game="battlecats"), dict(good, rules=[{"when": "always"}]),
               dict(good, rules=[{"when": {"all": [cond("money", ">=", 1.5)]}, "do": {"action": "wait"}}]),
               dict(good, rules=[{"when": {"all": [cond("money", ">=", -1)]}, "do": {"action": "wait"}}]),
               dict(good, rules=[{"when": "always", "do": {"action": "build", "building": "wall", "x": -1, "y": 0}}]),
               dict(good, rules=[{"when": "always", "do": {"action": "deploy", "unit": "soldier", "x": 0, "y": -2}}])]
        for d in bad:
            with self.assertRaises(ValueError, msg=d):
                render_rules_ja(d)


if __name__ == "__main__":
    unittest.main()
