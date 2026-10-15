"""観測と状態の記録のテスト(要件 5.1, 5.2, 5.5、設計 Arena)。"""
import dataclasses
import unittest

import helpers  # noqa: F401  sys.path の設定

from arena_interface.validate import validate_observation, validate_state  # noqa: E402
from battlecats_engine import rules  # noqa: E402
from battlecats_engine.arena import Arena  # noqa: E402
from battlecats_engine.combat import UnitState  # noqa: E402

KEYS = {"game", "tick", "player", "money", "income", "my_base_hp", "enemy_base_hp", "my_units",
        "enemy_units", "available_actions", "spawn_cooldowns"}


def arena(**kw):
    return Arena(dataclasses.replace(rules.SCENARIOS["basic"], start_money=1000, **kw))


class TestObservation(unittest.TestCase):
    def test_initial_observation_passes_contract_and_has_all_cooldowns(self):
        a = arena()
        for p in (0, 1):
            obs = a.observe(p)
            self.assertEqual(validate_observation(obs), [])
            self.assertEqual(set(obs), KEYS)
            self.assertEqual(obs["game"], "battlecats")
            self.assertEqual((obs["tick"], obs["player"], obs["money"], obs["income"]),
                             (0, p, 1000, rules.START_INCOME))
            self.assertEqual(obs["spawn_cooldowns"], {k: 0 for k in rules.UNITS})
            self.assertEqual(obs["available_actions"], ["spawn", "upgrade_income", "wait"])

    def test_units_split_by_side_in_id_order_with_contract_names(self):
        a = arena(base_hp=500)
        a.base_hp[1] = 420
        a.units += [UnitState(id=3, owner=1, type="archer", position=90, hp=50, origin=7),
                    UnitState(id=1, owner=0, type="shield", position=4, hp=300),
                    UnitState(id=2, owner=0, type="swordsman", position=9, hp=80, attack_wait=1)]
        o0, o1 = a.observe(0), a.observe(1)
        self.assertEqual(o0["my_units"], [{"id": 1, "type": "shield", "position": 4, "hp": 300},
                                          {"id": 2, "type": "swordsman", "position": 9, "hp": 80}])
        self.assertEqual(o0["enemy_units"], [{"id": 3, "type": "archer", "position": 90, "hp": 50}])
        self.assertEqual(o1["my_units"], o0["enemy_units"])
        self.assertEqual(o1["enemy_units"], o0["my_units"])
        self.assertEqual((o0["my_base_hp"], o0["enemy_base_hp"]), (500, 420))
        self.assertEqual((o1["my_base_hp"], o1["enemy_base_hp"]), (420, 500))
        for o in (o0, o1):
            self.assertEqual(validate_observation(o), [])

    def test_cooldowns_are_per_player(self):
        a = arena()
        a.act(0, {"action": "spawn", "unit": "shield"})
        self.assertEqual(a.observe(0)["spawn_cooldowns"]["shield"], rules.UNITS["shield"].spawn_cooldown)
        self.assertEqual(a.observe(1)["spawn_cooldowns"], {k: 0 for k in rules.UNITS})
        self.assertEqual(validate_observation(a.observe(0)), [])

    def test_both_sides_observe_same_moment(self):
        # 両陣営の観測を先に取ってから行動を適用すれば、相手の行動は観測に入らない
        a = arena()
        obs = [a.observe(0), a.observe(1)]
        a.act(0, {"action": "spawn", "unit": "swordsman"})
        self.assertEqual(obs[1]["enemy_units"], [])
        self.assertEqual(obs[0]["tick"], obs[1]["tick"])
        self.assertEqual(obs[1]["enemy_base_hp"], obs[0]["my_base_hp"])
        self.assertEqual(obs[0]["money"], 1000)
        self.assertEqual(obs[0]["spawn_cooldowns"]["swordsman"], 0)

    def test_observation_is_a_copy(self):
        a = arena()
        a.act(0, {"action": "spawn", "unit": "swordsman"})
        obs = a.observe(0)
        obs["my_units"][0]["hp"] = -5
        obs["spawn_cooldowns"]["swordsman"] = 0
        self.assertEqual(a.units[0].hp, rules.UNITS["swordsman"].hp)
        self.assertEqual(a.observe(0)["spawn_cooldowns"]["swordsman"], rules.UNITS["swordsman"].spawn_cooldown)

    def test_observations_stay_valid_over_ticks(self):
        a = arena()
        for t in range(30):
            if t % 5 == 0:
                a.act(0, {"action": "spawn", "unit": "swordsman"})
                a.act(1, {"action": "upgrade_income"})
            for p in (0, 1):
                self.assertEqual(validate_observation(a.observe(p)), [])
            a.start_tick()


class TestSnapshot(unittest.TestCase):
    def test_snapshot_contains_both_sides_and_passes_contract(self):
        a = arena()
        a.act(0, {"action": "spawn", "unit": "shield"})
        a.act(1, {"action": "upgrade_income"})
        a.snapshot()
        st = a.states[-1]
        self.assertEqual(validate_state(st), [])
        self.assertEqual(st["tick"], 0)
        self.assertEqual((st["money"], st["income"], st["base_hp"]), (a.money, a.income, a.base_hp))
        u = a.units[0]
        self.assertEqual(st["units"], [{"id": u.id, "owner": 0, "type": "shield", "position": u.position,
                                        "hp": u.hp}])
        st["money"][0] = -1
        self.assertNotEqual(a.money[0], -1)



class TestStateLog(unittest.TestCase):
    """状態ログが開始・間隔ごと・終了に並び、各記録が契約の検証を通る(要件 5.3, 5.4)。"""

    def run_to_end(self, **kw):
        import helpers as h
        a = arena(**kw)
        spawn = {"action": "spawn", "unit": "swordsman"}
        h.run_arena(a, [lambda o: spawn, lambda o: {"action": "spawn", "unit": "shield"}])
        return a

    def test_ticks_start_interval_and_end(self):
        a = self.run_to_end(max_ticks=45)
        self.assertEqual([s["tick"] for s in a.states], [0, 10, 20, 30, 40, 45])

    def test_end_on_interval_not_duplicated(self):
        a = self.run_to_end(max_ticks=40)
        self.assertEqual([s["tick"] for s in a.states], [0, 10, 20, 30, 40])

    def test_every_record_passes_contract_and_has_income(self):
        a = self.run_to_end(max_ticks=200, base_hp=300)
        self.assertTrue(any(s["units"] for s in a.states))
        for st in a.states:
            self.assertEqual(validate_state(st), [])
            self.assertEqual(set(st), {"tick", "money", "base_hp", "income", "units"})
            self.assertEqual([u["id"] for u in st["units"]], sorted(u["id"] for u in st["units"]))
        last = a.states[-1]
        self.assertEqual((last["tick"], last["base_hp"], last["money"]), (a.tick, a.base_hp, a.money))

if __name__ == "__main__":
    unittest.main()
