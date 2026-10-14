import string
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import messages as m

import battlecats_mock
import clash_mock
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


BC_CAT = battlecats_mock.catalog("basic")
CL_CAT = clash_mock.catalog("basic")  # 幅20×高さ12、先手は x=0〜9


def _bc_obs(player=0, money=150, units=()):
    return {"game": "battlecats", "tick": 0, "player": player, "money": money, "income": 10,
            "my_base_hp": 1000, "enemy_base_hp": 1000, "my_units": list(units), "enemy_units": [],
            "available_actions": ["spawn", "upgrade_income", "wait"]}


def _cl_obs(player=0, money=200, buildings=None):
    if buildings is None:
        buildings = [{"id": 1, "type": "town_hall", "x": 1, "y": 6, "hp": 300, "level": 1}]
    return {"game": "clash", "tick": 0, "player": player, "money": money, "income": 5,
            "my_base_hp": 300, "enemy_base_hp": 300, "my_units": [], "enemy_units": [],
            "available_actions": ["build", "upgrade", "train", "deploy", "wait"],
            "map": {"width": 20, "height": 12}, "my_buildings": buildings,
            "enemy_buildings": [], "trained": 0}


def _result(action, valid=True, reason="ok", before=150, after=150, events=(), player=0):
    return {"tick": 0, "player": player, "action": action, "valid": valid, "reason": reason,
            "money_before": before, "money_after": after, "events": list(events)}


class DescribeResultTests(unittest.TestCase):
    """成功・無効・待機の文章化(4.1, 4.2, 4.3, 4.5)。"""

    def test_spawn_success(self):
        r = _result({"action": "spawn", "unit": "swordsman"}, before=150, after=100,
                    events=[{"tick": 0, "event": "spawn", "player": 0, "unit": "swordsman", "id": 3}])
        text = m.describe_result("battlecats", r, _bc_obs(), BC_CAT)
        self.assertEqual(text, "剣士を召喚しました(ID 3)。資金 150→100")

    def test_upgrade_income_success(self):
        r = _result({"action": "upgrade_income"}, before=300, after=100,
                    events=[{"tick": 0, "event": "upgrade_income", "player": 0, "income": 15}])
        text = m.describe_result("battlecats", r, _bc_obs(money=300), BC_CAT)
        self.assertIn("収入", text)
        self.assertIn("15", text)
        self.assertIn("資金 300→100", text)

    def test_build_success(self):
        r = _result({"action": "build", "building": "tower", "x": 3, "y": 4}, before=200, after=100,
                    events=[{"tick": 0, "event": "build", "player": 0, "building": "tower", "id": 5, "x": 3, "y": 4}])
        text = m.describe_result("clash", r, _cl_obs(), CL_CAT)
        for part in ("防衛塔", "ID 5", "x=3", "y=4", "資金 200→100"):
            self.assertIn(part, text)

    def test_upgrade_success_shows_level(self):
        r = _result({"action": "upgrade", "building_id": 1}, before=200, after=150,
                    events=[{"tick": 0, "event": "upgrade", "player": 0, "id": 1, "level": 2}])
        text = m.describe_result("clash", r, _cl_obs(), CL_CAT)
        for part in ("タウンホール", "ID 1", "強化", "レベル 2", "資金 200→150"):
            self.assertIn(part, text)

    def test_train_and_deploy_success(self):
        r = _result({"action": "train", "unit": "archer"}, before=200, after=140,
                    events=[{"tick": 0, "event": "train", "player": 0, "unit": "archer"}])
        text = m.describe_result("clash", r, _cl_obs(), CL_CAT)
        self.assertIn("弓兵を訓練しました", text)
        self.assertIn("資金 200→140", text)
        r = _result({"action": "deploy", "unit": "soldier", "x": 2, "y": 3}, before=140, after=140,
                    events=[{"tick": 0, "event": "deploy", "player": 0, "unit": "soldier", "id": 9, "x": 2, "y": 3}])
        text = m.describe_result("clash", r, _cl_obs(), CL_CAT)
        for part in ("兵士を出撃", "ID 9", "x=2", "y=3", "資金 140→140"):
            self.assertIn(part, text)

    def test_wait(self):
        for game, obs, cat in (("battlecats", _bc_obs(), BC_CAT), ("clash", _cl_obs(), CL_CAT)):
            self.assertEqual(m.describe_result(game, _result({"action": "wait"}), obs, cat), "待機しました")

    def test_invalid_result_uses_reason(self):
        r = _result({"action": "spawn", "unit": "archer"}, valid=False, reason="insufficient_money",
                    before=120, after=120,
                    events=[{"tick": 0, "event": "invalid_action", "player": 0, "reason": "insufficient_money"}])
        text = m.describe_result("battlecats", r, _bc_obs(money=120), BC_CAT)
        self.assertIn("資金が足りません", text)
        self.assertIn("必要 150円", text)
        self.assertIn("所持 120円", text)

    def test_insufficient_money_values_from_catalog_and_observation(self):
        cost = BC_CAT["units"]["shield"]["cost"]
        text = m.describe_invalid("battlecats", "insufficient_money", {"action": "spawn", "unit": "shield"},
                                  _bc_obs(money=40), BC_CAT, 40)
        self.assertIn(f"必要 {cost}円", text)
        self.assertIn("所持 40円", text)
        text = m.describe_invalid("battlecats", "insufficient_money", {"action": "upgrade_income"},
                                  _bc_obs(money=40), BC_CAT, 40)
        self.assertIn(f"必要 {BC_CAT['upgrade_income']['cost']}円", text)
        text = m.describe_invalid("clash", "insufficient_money",
                                  {"action": "build", "building": "mine", "x": 2, "y": 2}, _cl_obs(money=10), CL_CAT, 10)
        self.assertIn(f"必要 {CL_CAT['buildings']['mine']['cost']}円", text)
        text = m.describe_invalid("clash", "insufficient_money", {"action": "train", "unit": "archer"},
                                  _cl_obs(money=10), CL_CAT, 10)
        self.assertIn(f"必要 {CL_CAT['units']['archer']['train_cost']}円", text)
        # 強化は観測の建物レベル × カタログの cost_per_level
        obs = _cl_obs(money=10, buildings=[{"id": 4, "type": "tower", "x": 3, "y": 3, "hp": 170, "level": 2}])
        text = m.describe_invalid("clash", "insufficient_money", {"action": "upgrade", "building_id": 4},
                                  obs, CL_CAT, 10)
        self.assertIn(f"必要 {2 * CL_CAT['upgrade']['cost_per_level']}円", text)
        self.assertIn("所持 10円", text)

    def test_limits_in_explanation(self):
        text = m.describe_invalid("battlecats", "unit_limit", {"action": "spawn", "unit": "swordsman"},
                                  _bc_obs(), BC_CAT, 150)
        self.assertIn(f"上限 {BC_CAT['unit_limit']}", text)
        text = m.describe_invalid("battlecats", "income_cap", {"action": "upgrade_income"}, _bc_obs(), BC_CAT, 500)
        self.assertIn(f"上限 {BC_CAT['upgrade_income']['cap']}", text)
        text = m.describe_invalid("clash", "max_level", {"action": "upgrade", "building_id": 1},
                                  _cl_obs(), CL_CAT, 200)
        self.assertIn(f"最大レベル {CL_CAT['upgrade']['max_level']}", text)

    def test_out_of_bounds_shows_build_range_and_board(self):
        action = {"action": "build", "building": "wall", "x": 15, "y": 2}
        text = m.describe_invalid("clash", "out_of_bounds", action, _cl_obs(player=0), CL_CAT, 200)
        for part in ("x=0〜9", "y=0〜11", "幅20", "高さ12"):
            self.assertIn(part, text)
        text = m.describe_invalid("clash", "out_of_bounds", action, _cl_obs(player=1), CL_CAT, 200)
        self.assertIn("x=10〜19", text)
        text = m.describe_invalid("clash", "out_of_bounds", {"action": "deploy", "unit": "soldier", "x": 99, "y": 0},
                                  _cl_obs(), CL_CAT, 200)
        self.assertIn("幅20", text)
        self.assertNotIn("建設", text)

    def test_every_reason_has_a_sentence(self):
        for game, obs, cat in (("battlecats", _bc_obs(), BC_CAT), ("clash", _cl_obs(), CL_CAT)):
            for reason in v.INVALID_REASONS:
                text = m.describe_invalid(game, reason, {"action": "wait"}, obs, cat, 0)
                self.assertIn(m.REASON_TEXT[reason], text, (game, reason))

    def test_missing_values_fall_back_to_plain_sentence(self):
        # 建物が観測に無い・カタログに値が無いときは値なしの文
        text = m.describe_invalid("clash", "insufficient_money", {"action": "upgrade", "building_id": 77},
                                  _cl_obs(), CL_CAT, 5)
        self.assertIn("資金が足りません", text)
        self.assertNotIn("必要", text)
        text = m.describe_invalid("battlecats", "unit_limit", {"action": "spawn"}, _bc_obs(), {}, 0)
        self.assertIn("ユニット数が上限", text)

    def test_with_real_engine_results(self):
        got = []

        class Bot:
            def __init__(self, actions):
                self.actions = list(actions)

            def decide(self, obs):
                self.obs = obs
                return self.actions.pop(0) if self.actions else {"action": "wait"}

            def on_action_result(self, result):
                if result["player"] == 0:
                    got.append(m.describe_result("battlecats", result, self.obs, BC_CAT))

        bot = Bot([{"action": "spawn", "unit": "swordsman"}, {"action": "spawn", "unit": "archer"}])
        battlecats_mock.run_match([bot, Bot([])], battlecats_mock.Scenario("t", max_ticks=10))
        self.assertEqual(got[0], "剣士を召喚しました(ID 1)。資金 150→100")
        self.assertIn("資金が足りません", got[1])
        self.assertIn("必要 150円", got[1])
        self.assertIn("所持 110円", got[1])  # tick 5 の収入 +10 の後


if __name__ == "__main__":
    unittest.main()
