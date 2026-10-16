"""観測と状態ログのテスト(要件 10.1〜10.5、設計 Arena)。

観測が契約 0.3 の検証を通り、地形・訓練済みの内訳・訓練中の列を含み、両陣営に同じ時点の状態を渡す。
状態ログが開始・状態記録間隔ごと・終了に並び、各記録が契約の状態の検証を通る。
"""
import dataclasses
import json
import unittest

import helpers  # noqa: F401  sys.path の設定
from helpers import skirmish

from arena_interface.validate import validate_observation, validate_state  # noqa: E402
from clash_engine import grid, rules  # noqa: E402
from clash_engine.arena import Arena  # noqa: E402

KEYS = {"game", "tick", "player", "money", "income", "my_base_hp", "enemy_base_hp", "my_units", "enemy_units",
        "available_actions", "map", "my_buildings", "enemy_buildings", "trained", "trained_units", "training"}


def busy_arena():
    a = Arena("basic")
    a.money = [2000, 2000]
    a.act(0, {"action": "build", "building": "barracks", "x": 3, "y": 3})
    a.act(0, {"action": "build", "building": "mine", "x": 2, "y": 2})
    a.act(0, {"action": "upgrade", "building_id": 4})
    a.act(0, {"action": "train", "unit": "archer"})
    a.act(0, {"action": "train", "unit": "soldier"})
    a.trained[0]["soldier"] = 2
    a.act(0, {"action": "deploy", "unit": "soldier", "x": 6, "y": 6})
    a.trained[1]["archer"] = 1
    a.act(1, {"action": "deploy", "unit": "archer", "x": 12, "y": 4})
    return a


class TestObservation(unittest.TestCase):
    def test_initial_observation_valid_for_both(self):
        a = Arena("basic")
        for p in (0, 1):
            obs = a.observe(p)
            self.assertEqual(validate_observation(obs, "clash"), [])
            self.assertEqual(set(obs), KEYS)
            self.assertEqual((obs["game"], obs["tick"], obs["player"], obs["money"]), ("clash", 0, p, 300))
            self.assertEqual(obs["income"], rules.START_INCOME)
            hp = rules.BUILDINGS["town_hall"].levels[0].hp
            self.assertEqual((obs["my_base_hp"], obs["enemy_base_hp"]), (hp, hp))
            self.assertEqual(obs["available_actions"], ["build", "upgrade", "train", "deploy", "wait"])
            self.assertEqual(obs["trained"], 0)
            self.assertEqual(obs["trained_units"], {"soldier": 0, "archer": 0})
            self.assertEqual(obs["training"], [])
            self.assertEqual(obs["my_buildings"][0]["id"], 1 + p)

    def test_map_has_size_and_obstacles(self):
        for name in ("basic", "wide"):
            sc = rules.SCENARIOS[name]
            m = Arena(name).observe(0)["map"]
            self.assertEqual((m["width"], m["height"]), (sc.width, sc.height))
            self.assertEqual(sorted(map(tuple, m["obstacles"])), sorted(grid.all_obstacles(sc)))
            self.assertEqual(m["obstacles"], sorted(m["obstacles"]))
        self.assertEqual(Arena("short").observe(1)["map"]["obstacles"], [])

    def test_busy_observation_contents(self):
        a = busy_arena()
        o0, o1 = a.observe(0), a.observe(1)
        for o in (o0, o1):
            self.assertEqual(validate_observation(o, "clash"), [])
        self.assertEqual(o0["income"], rules.START_INCOME + rules.BUILDINGS["mine"].levels[1].income)
        self.assertEqual(o0["trained_units"], {"soldier": 1, "archer": 0})
        self.assertEqual(o0["trained"], 1)
        self.assertEqual(o0["training"], [{"unit": "archer", "remaining": rules.UNITS["archer"].train_time},
                                          {"unit": "soldier", "remaining": rules.UNITS["soldier"].train_time}])
        self.assertEqual(o1["training"], [])
        self.assertEqual(o0["my_units"], [{"id": 5, "type": "soldier", "x": 6, "y": 6, "hp": 90}])
        self.assertEqual(o0["enemy_units"], [{"id": 6, "type": "archer", "x": 12, "y": 4, "hp": 45}])
        self.assertEqual(o1["my_units"], o0["enemy_units"])
        self.assertEqual([b["id"] for b in o0["my_buildings"]], [1, 3, 4])
        self.assertEqual(o0["my_buildings"][2], {"id": 4, "type": "mine", "x": 2, "y": 2,
                                                 "hp": rules.BUILDINGS["mine"].levels[1].hp, "level": 2})
        self.assertEqual(o1["enemy_buildings"], o0["my_buildings"])
        self.assertNotIn("origin", json.dumps(o0))

    def test_both_players_observe_same_moment(self):
        a = busy_arena()
        o0, o1 = a.observe(0), a.observe(1)
        before = json.dumps(o1, sort_keys=True)
        a.act(0, {"action": "build", "building": "tower", "x": 4, "y": 4})
        a.act(0, {"action": "train", "unit": "soldier"})
        self.assertEqual(json.dumps(o1, sort_keys=True), before)
        self.assertNotIn(4, [b["x"] for b in o1["enemy_buildings"] if b["type"] == "tower"])
        self.assertEqual(o0["money"] - a.money[0], 100 + 30)
        self.assertNotEqual(a.observe(1), o1)

    def test_base_hp_follows_town_hall(self):
        a = Arena("basic")
        a.buildings[1].hp = 0
        o = a.observe(0)
        self.assertEqual((o["my_base_hp"], o["enemy_base_hp"]), (600, 0))


STATE_KEYS = {"tick", "money", "base_hp", "income", "units", "buildings", "trained_units"}


def run_out(a):
    while not a.finished():
        a.step()
    return a


class TestStateLog(unittest.TestCase):
    def test_start_state_is_recorded(self):
        a = Arena("short")
        self.assertEqual([s["tick"] for s in a.states], [0])
        hp = rules.BUILDINGS["town_hall"].levels[0].hp
        self.assertEqual(a.states[0]["base_hp"], [hp, hp])
        self.assertEqual(a.states[0]["money"], [300, 300])

    def test_ticks_start_interval_end_without_duplicate(self):
        a = run_out(Arena("short"))
        self.assertEqual([s["tick"] for s in a.states], [0, 10, 20])
        a.close("max_ticks")
        self.assertEqual([s["tick"] for s in a.states], [0, 10, 20])

    def test_end_state_added_when_not_on_interval(self):
        a = run_out(Arena(dataclasses.replace(rules.SCENARIOS["short"], max_ticks=25)))
        a.close("max_ticks")
        self.assertEqual([s["tick"] for s in a.states], [0, 10, 20, 25])

    def test_stopped_mid_way_records_end_state(self):
        a = Arena("basic")
        for _ in range(7):
            a.step()
        a.close("stopped", stopped_by=0)
        self.assertEqual([s["tick"] for s in a.states], [0, 7])

    def test_every_state_passes_contract_and_has_full_board(self):
        a = skirmish()
        for _ in range(60):
            a.step()
        a.close("stopped", stopped_by=1)
        self.assertGreater(len(a.states), 3)
        for st in a.states:
            self.assertEqual(validate_state(st, "clash"), [], st)
            self.assertEqual(set(st), STATE_KEYS)
        st = a.states[-1]
        self.assertEqual(st["tick"], a.tick)
        self.assertEqual(st["money"], a.money)
        self.assertEqual(st["base_hp"], [a.town_hall(0).hp, a.town_hall(1).hp])
        self.assertEqual(st["income"], [a.observe(p)["income"] for p in (0, 1)])
        self.assertEqual(st["units"], [{"id": u.id, "owner": u.owner, "type": u.type, "x": u.x, "y": u.y,
                                        "hp": u.hp} for u in sorted(a.units, key=lambda u: u.id)])
        self.assertEqual(st["buildings"], [{"id": b.id, "owner": b.owner, "type": b.type, "x": b.x, "y": b.y,
                                            "hp": b.hp, "level": b.level}
                                           for b in sorted(a.buildings, key=lambda b: b.id)])
        self.assertEqual(st["trained_units"], [dict(a.trained[0]), dict(a.trained[1])])
        self.assertNotIn("origin", json.dumps(a.states))

    def test_states_are_snapshots(self):
        a = skirmish()
        first = json.dumps(a.states[0], sort_keys=True)
        for _ in range(10):
            a.step()
        self.assertEqual(json.dumps(a.states[0], sort_keys=True), first)


if __name__ == "__main__":
    unittest.main()
