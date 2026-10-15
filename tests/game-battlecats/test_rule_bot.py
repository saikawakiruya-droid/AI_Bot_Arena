"""契約のルールJSONで動くルール型ボットのテスト(要件 9.1〜9.5、設計 RuleBot)。"""
import copy
import json
import unittest

import helpers  # sys.path の設定

from battlecats_bots import RuleBot, RuleBotError, RuleTextError, parse_rules_ja  # noqa: E402
from battlecats_engine.rules import catalog  # noqa: E402

WAIT = {"action": "wait"}
SWORD = {"action": "spawn", "unit": "swordsman"}
SHIELD = {"action": "spawn", "unit": "shield"}
ARCHER = {"action": "spawn", "unit": "archer"}
UP = {"action": "upgrade_income"}


def unit(i, t="swordsman"):
    return {"id": i, "type": t, "position": 10, "hp": 50}


def obs(money=0, income=10, tick=0, my_base_hp=1000, enemy_base_hp=1000, mine=0, enemies=0, cooldowns=None):
    o = {"game": "battlecats", "tick": tick, "player": 0, "money": money, "income": income,
         "my_base_hp": my_base_hp, "enemy_base_hp": enemy_base_hp,
         "my_units": [unit(i) for i in range(mine)], "enemy_units": [unit(100 + i) for i in range(enemies)],
         "available_actions": ["spawn", "upgrade_income", "wait"]}
    if cooldowns is not None:
        o["spawn_cooldowns"] = cooldowns
    return o


def doc(*rules):
    return {"schema_version": "0.1", "game": "battlecats", "rules": copy.deepcopy([{"when": w, "do": d} for w, d in rules])}


def c(var, op, value):
    return {"all": [{"var": var, "op": op, "value": value}]}


class TestEvaluation(unittest.TestCase):
    def test_first_matching_rule_wins(self):
        bot = RuleBot(doc((c("money", ">=", 150), ARCHER), (c("money", ">=", 50), SWORD), ("always", UP)))
        self.assertEqual(bot.decide(obs(money=200)), ARCHER)
        self.assertEqual(bot.decide(obs(money=60)), SWORD)
        self.assertEqual(bot.decide(obs(money=0)), UP)

    def test_all_conditions_must_hold(self):
        when = {"all": [{"var": "money", "op": ">=", "value": 100}, {"var": "enemy_count", "op": ">", "value": 1}]}
        bot = RuleBot(doc((when, SHIELD)))
        self.assertEqual(bot.decide(obs(money=100, enemies=2)), SHIELD)
        self.assertEqual(bot.decide(obs(money=100, enemies=1)), WAIT)
        self.assertEqual(bot.decide(obs(money=99, enemies=2)), WAIT)

    def test_no_match_waits(self):
        self.assertEqual(RuleBot(doc((c("tick", ">", 5), SWORD))).decide(obs(tick=5)), WAIT)
        self.assertEqual(RuleBot(doc()).decide(obs()), WAIT)

    def test_variables_map_to_observation(self):
        o = obs(money=7, income=15, tick=30, my_base_hp=400, enemy_base_hp=900, mine=3, enemies=4)
        for var, val in (("money", 7), ("income", 15), ("tick", 30), ("my_base_hp", 400),
                         ("enemy_base_hp", 900), ("my_unit_count", 3), ("enemy_count", 4)):
            self.assertEqual(RuleBot(doc((c(var, "==", val), SWORD))).decide(o), SWORD, var)
            self.assertEqual(RuleBot(doc((c(var, "!=", val), SWORD))).decide(o), WAIT, var)

    def test_operators(self):
        o = obs(money=10)
        for op, val, hit in ((">=", 10, True), (">", 10, False), ("<=", 10, True), ("<", 10, False),
                             ("==", 10, True), ("!=", 10, False), (">", 9, True), ("<", 11, True)):
            self.assertEqual(RuleBot(doc((c("money", op, val), SWORD))).decide(o) == SWORD, hit, (op, val))


class TestCatalogSkip(unittest.TestCase):
    def setUp(self):
        self.cat = catalog()

    def test_skips_unaffordable_spawn_only_with_catalog(self):
        d = doc(("always", ARCHER), ("always", SWORD))
        o = obs(money=60)
        self.assertEqual(RuleBot(d, catalog=self.cat).decide(o), SWORD)
        self.assertEqual(RuleBot(d).decide(o), ARCHER)

    def test_skips_cooldown(self):
        d = doc(("always", SWORD), ("always", SHIELD))
        o = obs(money=500, cooldowns={"swordsman": 4, "shield": 0, "archer": 0})
        self.assertEqual(RuleBot(d, catalog=self.cat).decide(o), SHIELD)
        self.assertEqual(RuleBot(d).decide(o), SWORD)

    def test_skips_income_cap(self):
        d = doc(("always", UP), ("always", SWORD))
        o = obs(money=500, income=self.cat["upgrade_income"]["cap"])
        self.assertEqual(RuleBot(d, catalog=self.cat).decide(o), SWORD)
        self.assertEqual(RuleBot(d).decide(o), UP)

    def test_all_skipped_waits(self):
        self.assertEqual(RuleBot(doc(("always", ARCHER)), catalog=self.cat).decide(obs(money=0)), WAIT)


class TestConstruction(unittest.TestCase):
    def test_invalid_docs_rejected_with_japanese_reason(self):
        good = doc(("always", WAIT))
        bad = [None, [], {}, dict(good, game="clash"), dict(good, game="chess"), dict(good, rules="x"),
               dict(good, rules=5), dict(good, rules=[{"when": "always"}]),
               dict(good, rules=[{"when": c("hp", ">=", 1), "do": WAIT}]),
               dict(good, rules=[{"when": "always", "do": {"action": "fly"}}])]
        for d in bad:
            with self.assertRaises(RuleBotError, msg=d) as cm:
                RuleBot(d)
            self.assertIsInstance(cm.exception, ValueError)
            self.assertIn("ルール型ボット", str(cm.exception))

    def test_clash_rejected_mentions_game(self):
        with self.assertRaises(RuleBotError) as cm:
            RuleBot(dict(doc(("always", WAIT)), game="clash"))
        self.assertIn("battlecats", str(cm.exception))

    def test_contract_sample_accepted(self):
        d = json.loads((helpers.ROOT / "arena-interface/samples/rule_bot_battlecats.json").read_text(encoding="utf-8"))
        self.assertEqual(RuleBot(d).decide(obs(money=160, enemies=2)), ARCHER)

    def test_from_text(self):
        bot = RuleBot.from_text("資金が100以上なら盾兵を召喚\n常になら待機", catalog=catalog(), name="r1")
        self.assertEqual(bot.name, "r1")
        self.assertEqual(bot.decide(obs(money=100)), SHIELD)
        self.assertEqual(bot.decide(obs(money=99)), WAIT)

    def test_from_text_propagates_rule_text_error(self):
        with self.assertRaises(RuleTextError):
            RuleBot.from_text("体力が3以上なら待機")

    def test_default_name(self):
        self.assertEqual(RuleBot(doc()).name, "rule")

    def test_doc_is_copied(self):
        d = doc(("always", SWORD))
        bot = RuleBot(d)
        d["rules"][0]["do"]["unit"] = "archer"
        self.assertEqual(bot.decide(obs()), SWORD)


class TestDeterminism(unittest.TestCase):
    def test_same_observation_same_action_and_fresh_dict(self):
        bot = RuleBot(parse_rules_ja("敵の数が2以上なら弓兵を召喚\n資金が50以上なら剣士を召喚"), catalog=catalog())
        o = obs(money=200, enemies=3)
        before = copy.deepcopy(o)
        a1, a2 = bot.decide(o), bot.decide(o)
        self.assertEqual(a1, a2)
        self.assertIsNot(a1, a2)
        a1["unit"] = "shield"
        self.assertEqual(bot.decide(o), ARCHER)
        self.assertEqual(o, before)
        w1, w2 = bot.decide(obs()), bot.decide(obs())
        self.assertEqual(w1, WAIT)
        self.assertIsNot(w1, w2)


if __name__ == "__main__":
    unittest.main()
