"""契約のルールJSONで動くクラクラ型のルール型ボットのテスト(要件 13.2〜13.6、設計 RuleBot)。"""
import copy
import json
import unittest

import helpers  # sys.path の設定

from clash_bots import RuleBot, RuleBotError, RuleTextError, parse_rules_ja  # noqa: E402
from clash_engine.rules import catalog  # noqa: E402

CAT = catalog("basic")  # 幅20・高さ12。建設範囲 x 0..7 / 12..19、出撃範囲 x 0..9 / 10..19
WAIT = {"action": "wait"}
SOLDIER = {"action": "train", "unit": "soldier"}
ARCHER = {"action": "train", "unit": "archer"}


def build(kind, x, y):
    return {"action": "build", "building": kind, "x": x, "y": y}


def deploy(unit, x, y):
    return {"action": "deploy", "unit": unit, "x": x, "y": y}


def unit(i, t="soldier"):
    return {"id": i, "type": t, "x": 9, "y": 5, "hp": 50}


def obs(player=0, money=1000, income=6, tick=5, my_base_hp=600, enemy_base_hp=600, mine=0, enemies=0, **changes):
    th_x = 1 if player == 0 else 18
    o = {
        "game": "clash", "tick": tick, "player": player, "money": money, "income": income,
        "my_base_hp": my_base_hp, "enemy_base_hp": enemy_base_hp,
        "my_units": [unit(i) for i in range(mine)], "enemy_units": [unit(100 + i) for i in range(enemies)],
        "available_actions": ["build", "upgrade", "train", "deploy", "wait"],
        "map": {"width": 20, "height": 12, "obstacles": []},
        "my_buildings": [
            {"id": 1, "type": "town_hall", "x": th_x, "y": 6, "hp": 600, "level": 1},
            {"id": 3, "type": "barracks", "x": th_x + (1 if player == 0 else -1), "y": 3, "hp": 200, "level": 1},
        ],
        "enemy_buildings": [{"id": 2, "type": "town_hall", "x": 19 - th_x, "y": 6, "hp": 600, "level": 1}],
        "trained": 1, "trained_units": {"soldier": 1, "archer": 0}, "training": [],
    }
    o.update(changes)
    return o


def doc(*rules):
    return {"schema_version": "0.3", "game": "clash",
            "rules": copy.deepcopy([{"when": w, "do": d} for w, d in rules])}


def c(var, op, value):
    return {"all": [{"var": var, "op": op, "value": value}]}


class TestEvaluation(unittest.TestCase):
    def test_first_matching_rule_wins(self):
        bot = RuleBot(doc((c("money", ">=", 150), build("tower", 3, 4)), (c("money", ">=", 50), SOLDIER),
                          ("always", ARCHER)))
        self.assertEqual(bot.decide(obs(money=200)), build("tower", 3, 4))
        self.assertEqual(bot.decide(obs(money=60)), SOLDIER)
        self.assertEqual(bot.decide(obs(money=0)), ARCHER)

    def test_all_conditions_must_hold(self):
        when = {"all": [{"var": "money", "op": ">=", "value": 100}, {"var": "enemy_count", "op": ">", "value": 1}]}
        bot = RuleBot(doc((when, SOLDIER)))
        self.assertEqual(bot.decide(obs(money=100, enemies=2)), SOLDIER)
        self.assertEqual(bot.decide(obs(money=100, enemies=1)), WAIT)
        self.assertEqual(bot.decide(obs(money=99, enemies=2)), WAIT)

    def test_no_match_waits(self):
        self.assertEqual(RuleBot(doc((c("tick", ">", 5), SOLDIER))).decide(obs(tick=5)), WAIT)
        self.assertEqual(RuleBot(doc()).decide(obs()), WAIT)

    def test_variables_map_to_observation(self):
        o = obs(money=7, income=15, tick=30, my_base_hp=400, enemy_base_hp=900, mine=3, enemies=4)
        for var, val in (("money", 7), ("income", 15), ("tick", 30), ("my_base_hp", 400),
                         ("enemy_base_hp", 900), ("my_unit_count", 3), ("enemy_count", 4)):
            self.assertEqual(RuleBot(doc((c(var, "==", val), SOLDIER))).decide(o), SOLDIER, var)
            self.assertEqual(RuleBot(doc((c(var, "!=", val), SOLDIER))).decide(o), WAIT, var)

    def test_operators(self):
        o = obs(money=10)
        for op, val, hit in ((">=", 10, True), (">", 10, False), ("<=", 10, True), ("<", 10, False),
                             ("==", 10, True), ("!=", 10, False), (">", 9, True), ("<", 11, True)):
            self.assertEqual(RuleBot(doc((c("money", op, val), SOLDIER))).decide(o) == SOLDIER, hit, (op, val))


class TestMirror(unittest.TestCase):
    def test_first_player_keeps_coordinates(self):
        bot = RuleBot(doc((c("tick", "==", 1), build("mine", 2, 1)), ("always", deploy("soldier", 4, 5))))
        self.assertEqual(bot.decide(obs(player=0, tick=1)), build("mine", 2, 1))
        self.assertEqual(bot.decide(obs(player=0)), deploy("soldier", 4, 5))

    def test_second_player_mirrors_build_and_deploy_x(self):
        bot = RuleBot(doc((c("tick", "==", 1), build("mine", 2, 1)), ("always", deploy("soldier", 4, 5))))
        self.assertEqual(bot.decide(obs(player=1, tick=1)), build("mine", 17, 1))
        self.assertEqual(bot.decide(obs(player=1)), deploy("soldier", 15, 5))

    def test_mirror_uses_observed_width(self):
        bot = RuleBot(doc(("always", build("wall", 0, 0))))
        o = obs(player=1, map={"width": 30, "height": 14, "obstacles": []})
        self.assertEqual(bot.decide(o), build("wall", 29, 0))

    def test_other_actions_not_mirrored(self):
        up = {"action": "upgrade", "building_id": 1}
        for a in (SOLDIER, WAIT, up):
            self.assertEqual(RuleBot(doc(("always", a))).decide(obs(player=1)), a)


class TestCatalogSkip(unittest.TestCase):
    def check(self, first, o, second=SOLDIER):
        """カタログありなら first を飛ばして second、カタログなしなら first をそのまま返す。"""
        d = doc(("always", first), ("always", second))
        self.assertEqual(RuleBot(d, catalog=CAT).decide(o), second)
        self.assertEqual(RuleBot(d).decide(o), first)

    def test_unaffordable(self):
        self.check(build("barracks", 3, 9), obs(money=100), second=build("mine", 3, 9))  # 兵舎 120 / 鉱山 80
        self.check(ARCHER, obs(money=10), second=WAIT)

    def test_out_of_range(self):
        self.check(build("tower", 9, 4), obs())  # 建設範囲は x 0..7
        self.check(deploy("soldier", 12, 4), obs())  # 出撃範囲は x 0..9

    def test_occupied(self):
        self.check(build("tower", 1, 6), obs())  # タウンホールのマス
        self.check(build("tower", 4, 4), obs(map={"width": 20, "height": 12, "obstacles": [[4, 4]]}))

    def test_building_limit(self):
        o = obs()
        o["my_buildings"] += [{"id": 10 + i, "type": "mine", "x": 3, "y": i, "hp": 100, "level": 1} for i in range(2)]
        self.check(build("mine", 5, 5), o)

    def test_no_barracks(self):
        o = obs()
        o["my_buildings"] = o["my_buildings"][:1]
        self.check(SOLDIER, o, second=build("mine", 3, 9))

    def test_army_cap(self):
        self.check(SOLDIER, obs(mine=9), second=WAIT)  # 出撃中 9 + 訓練済み 1 = 上限 10

    def test_no_trained_units(self):
        self.check(deploy("archer", 4, 4), obs())  # 訓練済みの弓兵は0

    def test_judged_on_mirrored_coordinates(self):
        # 先手から見た (2,6) は後手では (17,6)。後手のタウンホールは (18,6)、兵舎は (17,3)
        # 反転後の (17,3) は兵舎で使用中なので飛ばし、(17,6) は空き(反転前の (2,6) なら後手の範囲外)
        d = doc(("always", build("tower", 2, 3)), ("always", build("tower", 2, 6)))
        self.assertEqual(RuleBot(d, catalog=CAT).decide(obs(player=1)), build("tower", 17, 6))
        # 反転後の (18,6) はタウンホールで使用中。カタログなしなら飛ばさない
        d2 = doc(("always", build("tower", 1, 6)), ("always", deploy("soldier", 5, 5)))
        self.assertEqual(RuleBot(d2, catalog=CAT).decide(obs(player=1)), deploy("soldier", 14, 5))
        self.assertEqual(RuleBot(d2).decide(obs(player=1)), build("tower", 18, 6))

    def test_catalog_of_smaller_board_judged_on_observed_board(self):
        """基本(幅20)のカタログで作ったボットも、幅30の盤面の後手では範囲を盤面に合わせて判定する。"""
        wide = {"width": 30, "height": 16, "obstacles": []}
        o = obs(player=1, map=wide)
        o["my_buildings"] = [{"id": 2, "type": "town_hall", "x": 28, "y": 8, "hp": 600, "level": 1}]
        o["enemy_buildings"] = [{"id": 1, "type": "town_hall", "x": 1, "y": 8, "hp": 600, "level": 1}]
        # 先手から見た (5,6) は後手では (24,6)。幅30の後手の建設範囲は x 18..29(幅20のカタログでは 12..19)
        d = doc(("always", build("barracks", 5, 6)), ("always", WAIT))
        self.assertEqual(RuleBot(d, catalog=CAT).decide(o), build("barracks", 24, 6))
        # 先手から見た (9,6) は後手では (20,6)。幅30の後手の出撃範囲は x 15..29
        d2 = doc(("always", deploy("soldier", 9, 6)), ("always", WAIT))
        self.assertEqual(RuleBot(d2, catalog=CAT).decide(o), deploy("soldier", 20, 6))
        # 盤面に合わせた範囲の外は飛ばす(幅30の後手の建設範囲は x 18 から)
        d3 = doc(("always", build("barracks", 12, 6)), ("always", WAIT))
        self.assertEqual(RuleBot(d3, catalog=CAT).decide(o), WAIT)

    def test_all_skipped_waits(self):
        self.assertEqual(RuleBot(doc(("always", ARCHER)), catalog=CAT).decide(obs(money=0)), WAIT)


class TestConstruction(unittest.TestCase):
    def test_invalid_docs_rejected_with_japanese_reason(self):
        good = doc(("always", WAIT))
        bad = [None, [], {}, dict(good, game="battlecats"), dict(good, game="chess"), dict(good, rules="x"),
               dict(good, rules=5), dict(good, rules=[{"when": "always"}]),
               dict(good, rules=[{"when": c("hp", ">=", 1), "do": WAIT}]),
               dict(good, rules=[{"when": "always", "do": {"action": "fly"}}]),
               dict(good, rules=[{"when": "always", "do": {"action": "build", "building": "castle", "x": 1, "y": 1}}])]
        for d in bad:
            with self.assertRaises(RuleBotError, msg=d) as cm:
                RuleBot(d)
            self.assertIsInstance(cm.exception, ValueError)
            self.assertIn("ルール型ボット", str(cm.exception))

    def test_other_game_rejected_mentions_game(self):
        with self.assertRaises(RuleBotError) as cm:
            RuleBot(dict(doc(("always", WAIT)), game="battlecats"))
        self.assertIn("clash", str(cm.exception))

    def test_contract_sample_accepted(self):
        d = json.loads((helpers.ROOT / "arena-interface/samples/rule_bot_clash.json").read_text(encoding="utf-8"))
        self.assertEqual(RuleBot(d).decide(obs(tick=3, money=100)), build("mine", 2, 1))
        self.assertEqual(RuleBot(d).decide(obs(player=1, tick=3, money=100)), build("mine", 17, 1))

    def test_from_text(self):
        bot = RuleBot.from_text("資金が100以上なら(2,1)に鉱山を建設\n常になら待機", catalog=CAT, name="r1")
        self.assertEqual(bot.name, "r1")
        self.assertEqual(bot.decide(obs(money=100)), build("mine", 2, 1))
        self.assertEqual(bot.decide(obs(player=1, money=100)), build("mine", 17, 1))
        self.assertEqual(bot.decide(obs(money=99)), WAIT)

    def test_from_text_propagates_rule_text_error(self):
        with self.assertRaises(RuleTextError):
            RuleBot.from_text("体力が3以上なら待機")

    def test_default_name(self):
        self.assertEqual(RuleBot(doc()).name, "rule")

    def test_doc_is_copied(self):
        d = doc(("always", build("mine", 2, 1)))
        bot = RuleBot(d)
        d["rules"][0]["do"]["x"] = 5
        self.assertEqual(bot.decide(obs()), build("mine", 2, 1))


class TestDeterminism(unittest.TestCase):
    def test_same_observation_same_action_and_fresh_dict(self):
        bot = RuleBot(parse_rules_ja("敵の数が2以上なら(3,4)に兵士を出撃\n資金が50以上なら兵士を訓練"), catalog=CAT)
        for player, expected in ((0, deploy("soldier", 3, 4)), (1, deploy("soldier", 16, 4))):
            o = obs(player=player, enemies=3)
            before = copy.deepcopy(o)
            a1, a2 = bot.decide(o), bot.decide(o)
            self.assertEqual(a1, expected)
            self.assertEqual(a1, a2)
            self.assertIsNot(a1, a2)
            a1["x"] = 0
            self.assertEqual(bot.decide(o), expected)
            self.assertEqual(o, before)
        w1, w2 = bot.decide(obs(money=0)), bot.decide(obs(money=0))
        self.assertEqual(w1, WAIT)
        self.assertIsNot(w1, w2)


if __name__ == "__main__":
    unittest.main()
