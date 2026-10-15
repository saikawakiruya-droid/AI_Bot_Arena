"""スクリプト型ボットの窓口と行動の実行可否の判定のテスト(要件 8.1〜8.3, 9.4, 11.2、設計 ScriptBot / Feasibility)。"""
import copy
import unittest

import helpers  # sys.path の設定

from battlecats_bots import ScriptBot, can_execute  # noqa: E402
from battlecats_engine.rules import catalog  # noqa: E402


def obs(money=1000, income=10, my_units=0, cooldowns=None):
    o = {"game": "battlecats", "tick": 0, "player": 0, "money": money, "income": income,
         "my_base_hp": 1000, "enemy_base_hp": 1000,
         "my_units": [{"id": i, "type": "swordsman", "position": 5, "hp": 100} for i in range(my_units)],
         "enemy_units": [], "available_actions": ["spawn", "upgrade_income", "wait"]}
    if cooldowns is not None:
        o["spawn_cooldowns"] = cooldowns
    return o


class TestScriptBot(unittest.TestCase):
    def test_function_becomes_bot_with_name(self):
        seen = []

        def decide(o):
            seen.append(o)
            return {"action": "spawn", "unit": "archer"}

        bot = ScriptBot(decide, name="mine")
        self.assertEqual(bot.name, "mine")
        o = obs()
        self.assertEqual(bot.decide(o), {"action": "spawn", "unit": "archer"})
        self.assertIs(seen[0], o)

    def test_default_name(self):
        self.assertEqual(ScriptBot(lambda o: {"action": "wait"}).name, "script")

    def test_return_value_passed_through_without_validation(self):
        bad = {"action": "fly"}
        self.assertIs(ScriptBot(lambda o: bad).decide(obs()), bad)

    def test_exception_propagates(self):
        def boom(o):
            raise ZeroDivisionError("x")

        with self.assertRaises(ZeroDivisionError):
            ScriptBot(boom).decide(obs())

    def test_bot_runs_in_engine_loop_and_errors_are_recorded(self):
        """エンジンの試合ループ(helpers.drive)にそのまま参加できる。例外はエンジン側で記録される。"""
        import battlecats_mock  # 試合ループの相手(本物の Match は別タスク)
        m = battlecats_mock.Match("short")
        calls = []

        def decide(o):
            calls.append(o["tick"])
            if len(calls) == 2:
                raise RuntimeError("bug")
            return {"action": "wait"}

        r = helpers.drive(m, [ScriptBot(decide), ScriptBot(lambda o: {"action": "wait"})])
        self.assertGreater(len(calls), 2)
        self.assertTrue(any(e.get("event") == "bot_error" for e in r.events))

    def test_no_loading_isolation_or_timeout_api(self):
        bot = ScriptBot(lambda o: {"action": "wait"})
        for attr in ("load", "from_file", "timeout", "sandbox"):
            self.assertFalse(hasattr(bot, attr), attr)


class TestCanExecute(unittest.TestCase):
    def setUp(self):
        self.cat = catalog()

    def test_wait_always(self):
        self.assertTrue(can_execute({"action": "wait"}, obs(money=0), self.cat))
        self.assertTrue(can_execute({"action": "wait"}, obs(money=0), None))

    def test_spawn_money(self):
        cost = self.cat["units"]["archer"]["cost"]
        self.assertTrue(can_execute({"action": "spawn", "unit": "archer"}, obs(money=cost), self.cat))
        self.assertFalse(can_execute({"action": "spawn", "unit": "archer"}, obs(money=cost - 1), self.cat))

    def test_spawn_unit_limit(self):
        lim = self.cat["unit_limit"]
        self.assertTrue(can_execute({"action": "spawn", "unit": "swordsman"}, obs(my_units=lim - 1), self.cat))
        self.assertFalse(can_execute({"action": "spawn", "unit": "swordsman"}, obs(my_units=lim), self.cat))

    def test_spawn_cooldown(self):
        cds = {"swordsman": 3, "shield": 0, "archer": 0}
        self.assertFalse(can_execute({"action": "spawn", "unit": "swordsman"}, obs(cooldowns=cds), self.cat))
        self.assertTrue(can_execute({"action": "spawn", "unit": "shield"}, obs(cooldowns=cds), self.cat))
        # spawn_cooldowns が無い・種類が無いときは残り0とみなす
        self.assertTrue(can_execute({"action": "spawn", "unit": "swordsman"}, obs(), self.cat))
        self.assertTrue(can_execute({"action": "spawn", "unit": "archer"}, obs(cooldowns={"swordsman": 3}), self.cat))

    def test_cooldown_checked_even_without_catalog(self):
        # 残りtickは観測の値なので、カタログが無くても判定する
        self.assertFalse(can_execute({"action": "spawn", "unit": "swordsman"}, obs(cooldowns={"swordsman": 1}), None))

    def test_upgrade_income(self):
        up = self.cat["upgrade_income"]
        a = {"action": "upgrade_income"}
        self.assertTrue(can_execute(a, obs(money=up["cost"], income=up["cap"] - 1), self.cat))
        self.assertFalse(can_execute(a, obs(money=up["cost"] - 1, income=10), self.cat))
        self.assertFalse(can_execute(a, obs(money=up["cost"], income=up["cap"]), self.cat))

    def test_malformed_actions_are_false(self):
        for a in ({"action": "fly"}, {"action": "spawn"}, {"action": "spawn", "unit": "dragon"}, "wait", None, 3):
            self.assertFalse(can_execute(a, obs(), self.cat), a)
            self.assertFalse(can_execute(a, obs(), None), a)

    def test_missing_catalog_values_do_not_block(self):
        poor = obs(money=0, income=999, my_units=99)
        self.assertTrue(can_execute({"action": "spawn", "unit": "archer"}, poor, None))
        self.assertTrue(can_execute({"action": "spawn", "unit": "archer"}, poor, {}))
        self.assertTrue(can_execute({"action": "upgrade_income"}, poor, {"units": {}}))
        partial = {"units": {"archer": {"cost": 150}}}
        self.assertFalse(can_execute({"action": "spawn", "unit": "archer"}, poor, partial))
        self.assertTrue(can_execute({"action": "spawn", "unit": "shield"}, poor, partial))
        self.assertTrue(can_execute({"action": "upgrade_income"}, poor, {"upgrade_income": {"step": 5}}))

    def test_does_not_mutate_inputs(self):
        o, c, a = obs(cooldowns={"archer": 2}), catalog(), {"action": "spawn", "unit": "archer"}
        before = copy.deepcopy((o, c, a))
        can_execute(a, o, c)
        self.assertEqual((o, c, a), before)


if __name__ == "__main__":
    unittest.main()
