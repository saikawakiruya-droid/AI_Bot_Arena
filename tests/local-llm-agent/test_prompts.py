"""2.5: 日本語の問い合わせ(システム文とユーザー文)の組み立て。"""
import json
import re
import unittest

import helpers
from helpers import catalog_for, obs_for

from arena_interface.validate import ACTIONS
from llm_agent.digest import BUILDING_NAMES, REASON_NAMES, UNIT_NAMES
from llm_agent.prompts import (MAX_UNITS_LISTED, PER_SEAT_KEYS, PromptContext, build_messages,
                               build_system, build_user)
from llm_agent.schemas import parse_action

GAMES = ("battlecats", "clash")
ADVICE_WORDS = ("有利", "不利", "おすすめ", "推奨", "戦略", "コツ", "べき", "優先")


def _compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _examples(system):
    """システム文の「形の例」の行から JSON を取り出す: {行動: 辞書}。"""
    out = {}
    for line in system.splitlines():
        m = re.match(r"^- (\w+)(.*?): (\{.*\})$", line)
        if m:
            out[m.group(1)] = json.loads(m.group(3))
    return out


class SystemTests(unittest.TestCase):
    def test_contains_catalog_values_as_is(self):
        for game in GAMES:
            cat = catalog_for(game)
            for player in (0, 1):
                system = build_system(game, cat, player, with_reason=False)
                for key, value in cat.items():
                    if key in PER_SEAT_KEYS:
                        continue
                    self.assertIn(_compact({key: value})[1:-1], system, (game, key))

    def test_per_seat_pairs_show_only_own_element(self):
        cat = helpers.clash_catalog()
        present = [k for k in PER_SEAT_KEYS if k in cat]
        self.assertEqual(set(present), {"build_x_range", "deploy_x_range", "town_hall_positions"})
        for player in (0, 1):
            system = build_system("clash", cat, player, with_reason=False)
            for key in present:
                self.assertIn(_compact({key: cat[key][player]})[1:-1], system, (player, key))
                self.assertNotIn(_compact(cat[key]), system, key)
                self.assertNotIn(_compact(cat[key][1 - player]), system.split(key, 1)[1][:40], key)
            self.assertIn(f"陣営{player}", system)

    def test_does_not_modify_catalog(self):
        cat = helpers.clash_catalog()
        before = json.dumps(cat, sort_keys=True)
        build_system("clash", cat, 1, with_reason=True)
        self.assertEqual(json.dumps(cat, sort_keys=True), before)

    def test_contains_output_promises(self):
        for game in GAMES:
            system = build_system(game, catalog_for(game), 0, with_reason=False)
            self.assertIn("JSON", system)
            self.assertIn("無効", system)
            self.assertIn("不要な項目", system)
            self.assertIn("1つ", system)

    def test_examples_cover_each_action_with_full_shape(self):
        for game in GAMES:
            for with_reason in (False, True):
                system = build_system(game, catalog_for(game), 0, with_reason=with_reason)
                ex = _examples(system)
                self.assertEqual(list(ex), list(ACTIONS[game]), (game, with_reason))
                for name, doc in ex.items():
                    action, detail = parse_action(json.dumps(doc), game)
                    self.assertIsNone(detail, (game, name, detail))
                    self.assertEqual(action["action"], name)
                    keys = list(doc)
                    if with_reason:
                        self.assertEqual(keys[0], "reason")
                        self.assertIn("80", system)
                    else:
                        self.assertNotIn("reason", keys)

    def test_has_no_strategy_advice(self):
        for game in GAMES:
            for player in (0, 1):
                for with_reason in (False, True):
                    system = build_system(game, catalog_for(game), player, with_reason)
                    for w in ADVICE_WORDS:
                        self.assertNotIn(w, system, (game, w))

    def test_same_input_gives_same_text(self):
        for game in GAMES:
            a = build_system(game, catalog_for(game), 1, True)
            b = build_system(game, catalog_for(game), 1, True)
            self.assertEqual(a, b)
            self.assertNotEqual(a, build_system(game, catalog_for(game), 0, True))

    def test_mentions_game_and_role(self):
        self.assertIn("にゃんこ型", build_system("battlecats", catalog_for("battlecats"), 0, False))
        self.assertIn("クラクラ型", build_system("clash", catalog_for("clash"), 0, False))
        self.assertIn("指揮官", build_system("clash", catalog_for("clash"), 0, False))

    def test_rejects_unknown_game_and_seat(self):
        with self.assertRaises(ValueError):
            build_system("chess", {}, 0, False)
        with self.assertRaises(ValueError):
            build_system("battlecats", catalog_for("battlecats"), 2, False)


class UserTests(unittest.TestCase):
    def test_battlecats_observation_values(self):
        obs = obs_for("battlecats", money=123, income=17, my_base_hp=950, enemy_base_hp=880,
                      spawn_cooldowns={"swordsman": 4, "shield": 0, "archer": 9})
        user = build_user("battlecats", obs, PromptContext(max_ticks=20))
        self.assertIn("tick 3/20", user)
        for s in ("123", "17", "950", "880"):
            self.assertIn(s, user)
        self.assertIn("クールタイム", user)
        self.assertIn("剣士(swordsman) 4", user)
        self.assertIn("弓兵(archer) 9", user)
        self.assertIn("id1", user)
        self.assertIn("HP90", user)
        self.assertIn("位置11", user)
        self.assertIn("位置87", user)
        self.assertTrue(user.rstrip().endswith("行動を JSON で1つ返してください。"))

    def test_tick_without_max(self):
        user = build_user("battlecats", obs_for("battlecats"), PromptContext())
        self.assertIn("tick 3", user)
        self.assertNotIn("tick 3/", user)

    def test_clash_observation_values(self):
        obs = obs_for("clash", trained=2, trained_units={"soldier": 2, "archer": 0},
                      training=[{"unit": "archer", "remaining": 3}],
                      my_units=[{"id": 9, "type": "soldier", "x": 5, "y": 6, "hp": 80}],
                      map={"width": 20, "height": 12, "obstacles": [[8, 2], [11, 9]]})
        user = build_user("clash", obs, PromptContext(max_ticks=20))
        self.assertIn("訓練済み", user)
        self.assertIn("兵士(soldier) 2", user)
        self.assertIn("訓練中", user)
        self.assertIn("弓兵(archer) 残り3tick", user)
        self.assertIn("幅20", user)
        self.assertIn("(8,2)", user)
        self.assertIn("(11,9)", user)
        self.assertIn("タウンホール(town_hall) id1 (1,6) HP300 Lv1", user)
        self.assertIn("防衛塔(tower) id3 (3,6) HP150 Lv1", user)
        self.assertIn("タウンホール(town_hall) id2 (18,6) HP300 Lv1", user)
        self.assertIn("兵士(soldier) id9 HP80 (5,6)", user)

    def test_units_are_listed_front_first(self):
        mine = [{"id": i, "type": "swordsman", "position": p, "hp": 100} for i, p in ((1, 5), (2, 30), (3, 18))]
        enemy = [{"id": i, "type": "archer", "position": p, "hp": 70} for i, p in ((4, 35), (5, 12), (6, 25))]
        obs0 = obs_for("battlecats", player=0, my_units=mine, enemy_units=enemy)
        u0 = build_user("battlecats", obs0, PromptContext())
        # 陣営0 は位置の大きい方へ進む: 味方は位置の大きい順、敵は位置の小さい順(こちらに近い順)
        self.assertLess(u0.index("id2 "), u0.index("id3 "))
        self.assertLess(u0.index("id3 "), u0.index("id1 "))
        self.assertLess(u0.index("id5 "), u0.index("id6 "))
        self.assertLess(u0.index("id6 "), u0.index("id4 "))
        obs1 = obs_for("battlecats", player=1, my_units=mine, enemy_units=enemy)
        u1 = build_user("battlecats", obs1, PromptContext())
        self.assertLess(u1.index("id1 "), u1.index("id3 "))
        self.assertLess(u1.index("id3 "), u1.index("id2 "))
        self.assertLess(u1.index("id4 "), u1.index("id6 "))

    def test_clash_units_front_first_by_x(self):
        mine = [{"id": i, "type": "soldier", "x": x, "y": 6, "hp": 90} for i, x in ((11, 3), (12, 9))]
        user = build_user("clash", obs_for("clash", my_units=mine), PromptContext())
        self.assertLess(user.index("id12 "), user.index("id11 "))

    def test_units_over_limit_are_counted(self):
        n = MAX_UNITS_LISTED + 3
        mine = [{"id": 100 + i, "type": "shield", "position": i, "hp": 300} for i in range(n)]
        user = build_user("battlecats", obs_for("battlecats", my_units=mine), PromptContext())
        self.assertEqual(MAX_UNITS_LISTED, 12)
        listed = [i for i in range(n) if f"id{100 + i} " in user]
        self.assertEqual(len(listed), MAX_UNITS_LISTED)
        self.assertEqual(listed, list(range(3, n)))   # 前線に近い(位置の大きい)12体
        self.assertIn("ほか 3 体", user)
        self.assertIn(f"{n}体", user)

    def test_empty_units(self):
        user = build_user("battlecats", obs_for("battlecats", my_units=[], enemy_units=[]), PromptContext())
        self.assertIn("味方のユニット: なし", user)
        self.assertIn("敵のユニット: なし", user)

    def test_available_actions(self):
        user = build_user("battlecats", obs_for("battlecats", available_actions=["upgrade_income", "wait"]),
                          PromptContext())
        self.assertIn("選べる行動: upgrade_income、wait", user)

    def test_last_action_and_invalid_reason(self):
        ctx = PromptContext(last_action={"action": "spawn", "unit": "archer"}, last_valid=False,
                            last_reason="insufficient_money")
        user = build_user("battlecats", obs_for("battlecats"), ctx)
        self.assertIn(_compact({"action": "spawn", "unit": "archer"}), user)
        self.assertIn("無効", user)
        self.assertIn(REASON_NAMES["insufficient_money"], user)
        self.assertIn("insufficient_money", user)

    def test_last_action_states(self):
        obs = obs_for("battlecats")
        self.assertIn("前回のあなたの行動: なし", build_user("battlecats", obs, PromptContext()))
        ok = build_user("battlecats", obs, PromptContext(last_action={"action": "wait"}, last_valid=True))
        self.assertIn("有効", ok)
        self.assertNotIn("無効", ok)
        unknown = build_user("battlecats", obs, PromptContext(last_action={"action": "wait"}))
        self.assertIn("未通知", unknown)
        odd = build_user("battlecats", obs, PromptContext(last_action={"action": "wait"}, last_valid=False,
                                                          last_reason="strange"))
        self.assertIn("strange", odd)

    def test_recent_events_and_omitted_count(self):
        ctx = PromptContext(recent=("t1 敵が盾兵を召喚(id5)", "t2 味方の行動が無効: 資金不足"), omitted=4)
        user = build_user("battlecats", obs_for("battlecats"), ctx)
        self.assertLess(user.index("t1 敵が盾兵を召喚(id5)"), user.index("t2 味方の行動が無効: 資金不足"))
        self.assertIn("(ほか 4 件は省略)", user)
        none = build_user("battlecats", obs_for("battlecats"), PromptContext(recent=("t1 x",)))
        self.assertNotIn("省略", none)
        self.assertIn("直近の出来事: なし", build_user("battlecats", obs_for("battlecats"), PromptContext()))

    def test_operator_notes_full_text(self):
        long = "弓兵を出して" + "。" * 500
        obs = obs_for("battlecats", operator_notes=[{"tick": 2, "text": long}, {"tick": 3, "text": "守って"}])
        user = build_user("battlecats", obs, PromptContext())
        self.assertIn("操作者の指示", user)
        self.assertIn(long, user)
        self.assertIn("守って", user)
        self.assertNotIn("操作者の指示", build_user("battlecats", obs_for("battlecats"), PromptContext()))

    def test_values_are_not_recomputed(self):
        # 観測の値をそのまま出す(資金が足りるかどうかなどは書かない)
        user = build_user("battlecats", obs_for("battlecats", money=0), PromptContext())
        self.assertIn("資金 0", user)
        for w in ADVICE_WORDS + ("足りない", "買えない"):
            self.assertNotIn(w, user)

    def test_both_games_with_real_engine_observations(self):
        import battlecats_engine
        import clash_engine
        from arena_interface.validate import validate_observation
        for game, eng in (("battlecats", battlecats_engine), ("clash", clash_engine)):
            seen = []

            class Bot:
                def decide(self, obs):
                    seen.append(obs)
                    return {"action": "wait"}
            eng.run_match([Bot(), Bot()], "short")
            self.assertTrue(seen, game)
            for obs in seen[:4]:
                self.assertEqual(validate_observation(obs, game), [])
                user = build_user(game, obs, PromptContext(max_ticks=catalog_for(game)["max_ticks"]))
                self.assertIn(f"tick {obs['tick']}/", user)
                self.assertIn(str(obs["money"]), user)

    def test_same_input_gives_same_text(self):
        ctx = PromptContext(recent=("t1 x",), omitted=1)
        for game in GAMES:
            self.assertEqual(build_user(game, obs_for(game), ctx), build_user(game, obs_for(game), ctx))

    def test_japanese_names_are_used(self):
        user = build_user("clash", obs_for("clash"), PromptContext())
        self.assertIn(BUILDING_NAMES["tower"], user)
        user = build_user("battlecats", obs_for("battlecats"), PromptContext())
        self.assertIn(UNIT_NAMES["battlecats"]["archer"], user)


class MessagesTests(unittest.TestCase):
    def test_build_messages(self):
        self.assertEqual(build_messages("S", "U"),
                         [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}])


if __name__ == "__main__":
    unittest.main()
