"""行動の判定のテスト(要件 3.1〜3.5, 3.7, 4.1, 4.3〜4.7, 9.1, 9.3, 1.7、設計 Arena)。

有効な建設・強化・訓練・出撃の効果、設計の判定順どおりの各理由、形式の誤りの理由がモックと同じ規則、
理由が契約の語彙だけ、由来オンのときの行動番号と建物・ユニットのID、マップの版。
"""
import copy
import unittest

import helpers  # noqa: F401  sys.path の設定

from arena_interface.validate import INVALID_REASONS, validate_event  # noqa: E402
from clash_engine import grid, rules  # noqa: E402
from clash_engine.arena import Arena  # noqa: E402
from clash_mock import engine as mock_engine  # noqa: E402


def build(kind, x, y):
    return {"action": "build", "building": kind, "x": x, "y": y}


def deploy(kind, x, y):
    return {"action": "deploy", "unit": kind, "x": x, "y": y}


def train(kind):
    return {"action": "train", "unit": kind}


def upgrade(bid):
    return {"action": "upgrade", "building_id": bid}


class Base(unittest.TestCase):
    def setUp(self):
        self.a = Arena("basic")

    def last(self, a=None):
        a = a or self.a
        return a.actions[-1]

    def reason(self, player, action, a=None):
        a = a or self.a
        a.act(player, action)
        return self.last(a)["reason"]

    def own(self, player, kind, a=None):
        a = a or self.a
        return [b for b in a.buildings if b.owner == player and b.type == kind]


class TestInitialState(Base):
    def test_town_halls_and_money(self):
        a = self.a
        th = [(b.id, b.owner, b.type, (b.x, b.y), b.level, b.hp) for b in a.buildings]
        hp = rules.BUILDINGS["town_hall"].levels[0].hp
        self.assertEqual(th, [(1, 0, "town_hall", grid.town_hall_position("basic", 0), 1, hp),
                              (2, 1, "town_hall", grid.town_hall_position("basic", 1), 1, hp)])
        self.assertEqual(a.money, [300, 300])
        self.assertEqual(a.units, [])
        self.assertEqual(a.trained, [{"soldier": 0, "archer": 0}, {"soldier": 0, "archer": 0}])
        self.assertEqual([len(q) for q in a.queues], [0, 0])
        self.assertEqual((a.tick, a.map_version), (0, 0))

    def test_accepts_scenario_object(self):
        sc = rules.SCENARIOS["wide"]
        self.assertIs(Arena(sc).sc, sc)


class TestBuild(Base):
    def test_valid_build_effects(self):
        a = self.a
        a.act(0, build("tower", 3, 2))
        b = self.own(0, "tower")[0]
        self.assertEqual((b.id, b.x, b.y, b.level, b.hp), (3, 3, 2, 1, rules.BUILDINGS["tower"].levels[0].hp))
        self.assertEqual(a.money[0], 300 - rules.BUILDINGS["tower"].cost)
        self.assertEqual(self.last(), {"tick": 0, "player": 0, "action": build("tower", 3, 2), "valid": True,
                                       "reason": "ok"})
        self.assertEqual(a.events[-1], {"tick": 0, "event": "build", "player": 0, "building": "tower", "id": 3,
                                        "x": 3, "y": 2, "level": 1})
        self.assertEqual(a.map_version, 1)
        self.assertEqual(a.metrics.spent, [100, 0])

    def test_barracks_can_be_built(self):
        self.a.act(1, build("barracks", 17, 3))
        self.assertEqual(self.last()["reason"], "ok")
        self.assertEqual(len(self.own(1, "barracks")), 1)

    def test_out_of_bounds(self):
        x0, x1 = grid.build_x_range(20, 0)
        for cell in ((x1 + 1, 2), (-1, 2), (2, -1), (2, 12), (15, 3)):
            self.assertEqual(self.reason(0, build("wall", *cell)), "out_of_bounds", cell)
        self.assertEqual(self.reason(1, build("wall", 2, 2)), "out_of_bounds")
        self.assertEqual(self.a.money, [300, 300])

    def test_occupied_by_building_or_obstacle(self):
        a = Arena("wide")   # 地形 (12,3) は建設範囲 [0, 11] の外なので、建物で確かめる
        self.assertEqual(self.reason(0, build("wall", 1, 8), a), "occupied")
        a.act(0, build("wall", 2, 2))
        self.assertEqual(self.reason(0, build("mine", 2, 2), a), "occupied")
        a2 = Arena(rules.Scenario("t", obstacles=((3, 3),)))
        self.assertEqual(self.reason(0, build("wall", 3, 3), a2), "occupied")
        self.assertEqual(self.reason(1, build("wall", 16, 3), a2), "occupied")

    def test_building_limit_by_town_hall_level(self):
        a = self.a
        a.money[0] = 10000
        limit = rules.TOWN_HALL_LEVELS[0].limits["tower"]
        for i in range(limit):
            self.assertEqual(self.reason(0, build("tower", 2, i)), "ok")
        self.assertEqual(self.reason(0, build("tower", 2, 9)), "building_limit")
        self.assertEqual(self.reason(0, upgrade(1)), "ok")    # タウンホールをレベル2に
        self.assertEqual(self.reason(0, build("tower", 2, 9)), "ok")

    def test_order_range_then_occupied_then_limit_then_money(self):
        a = self.a
        a.money[0] = 0
        self.assertEqual(self.reason(0, build("tower", 15, 6)), "out_of_bounds")
        self.assertEqual(self.reason(0, build("tower", 1, 6)), "occupied")
        a.money[0] = 1000
        a.act(0, build("barracks", 3, 3))
        a.money[0] = 0
        self.assertEqual(self.reason(0, build("barracks", 3, 3)), "occupied")
        self.assertEqual(self.reason(0, build("barracks", 4, 4)), "building_limit")
        self.assertEqual(self.reason(0, build("tower", 4, 4)), "insufficient_money")


class TestUpgrade(Base):
    def test_valid_upgrade_applies_level_performance(self):
        a = self.a
        a.money[0] = 1000
        a.act(0, build("tower", 3, 3))
        b = self.own(0, "tower")[0]
        b.hp -= 20
        v = a.map_version
        a.act(0, upgrade(b.id))
        lv = rules.BUILDINGS["tower"].levels
        self.assertEqual((b.level, b.hp), (2, lv[1].hp - 20))
        self.assertEqual(a.money[0], 1000 - 100 - lv[0].upgrade_cost)
        self.assertEqual(a.events[-1], {"tick": 0, "event": "upgrade", "player": 0, "id": b.id, "level": 2,
                                        "building": "tower"})
        self.assertEqual(a.map_version, v + 1)
        self.assertEqual(a.ledger.max_hp[0], rules.BUILDINGS["town_hall"].levels[0].hp + lv[1].hp)

    def test_town_hall_upgrade_raises_caps(self):
        a = self.a
        a.money[0] = 1000
        a.act(0, upgrade(1))
        self.assertEqual(a.buildings[0].level, 2)
        self.assertEqual(a.buildings[0].hp, rules.BUILDINGS["town_hall"].levels[1].hp)
        self.assertEqual(a.money[0], 1000 - 250)

    def test_not_found_max_level_money(self):
        a = self.a
        self.assertEqual(self.reason(0, upgrade(2)), "not_found")     # 相手のタウンホール
        self.assertEqual(self.reason(0, upgrade(99)), "not_found")
        a.buildings[0].level = rules.MAX_LEVEL
        a.money[0] = 0
        self.assertEqual(self.reason(0, upgrade(1)), "max_level")
        self.assertEqual(self.reason(1, upgrade(2)), "ok")
        a.money[1] = 0
        self.assertEqual(self.reason(1, upgrade(2)), "insufficient_money")


class TestTrain(Base):
    def test_no_barracks(self):
        self.assertEqual(self.reason(0, train("soldier")), "no_barracks")

    def test_valid_train_queues_unit(self):
        a = self.a
        a.act(0, build("barracks", 3, 3))
        a.act(0, train("archer"))
        self.assertEqual(self.last()["reason"], "ok")
        self.assertEqual(a.money[0], 300 - 120 - rules.UNITS["archer"].train_cost)
        self.assertEqual([(e.unit, e.remaining) for e in a.queues[0].entries],
                         [("archer", rules.UNITS["archer"].train_time)])
        self.assertEqual(a.events[-1], {"tick": 0, "event": "train", "player": 0, "unit": "archer",
                                        "remaining": rules.UNITS["archer"].train_time})

    def test_unit_limit_counts_deployed_trained_and_training(self):
        a = self.a
        a.money[0] = 10000
        a.act(0, build("barracks", 3, 3))
        cap = rules.TOWN_HALL_LEVELS[0].army_cap
        a.trained[0]["soldier"] = 3
        a.act(0, deploy("soldier", 5, 5))
        for _ in range(cap - 3):
            self.assertEqual(self.reason(0, train("soldier")), "ok")
        self.assertEqual(self.reason(0, train("soldier")), "unit_limit")
        a.money[0] = 0
        self.assertEqual(self.reason(0, train("soldier")), "unit_limit")

    def test_insufficient_money(self):
        a = self.a
        a.act(0, build("barracks", 3, 3))
        a.money[0] = rules.UNITS["archer"].train_cost - 1
        self.assertEqual(self.reason(0, train("archer")), "insufficient_money")
        self.assertEqual(self.reason(0, train("soldier")), "ok")


class TestDeploy(Base):
    def test_valid_deploy(self):
        a = self.a
        a.trained[1]["archer"] = 2
        a.act(1, deploy("archer", 12, 4))
        u = a.units[0]
        self.assertEqual((u.id, u.owner, u.type, u.x, u.y, u.hp), (3, 1, "archer", 12, 4, rules.UNITS["archer"].hp))
        self.assertEqual(a.trained[1]["archer"], 1)
        self.assertEqual(a.events[-1], {"tick": 0, "event": "deploy", "player": 1, "unit": "archer", "id": 3,
                                        "x": 12, "y": 4})
        self.assertEqual(a.metrics.spawned, [0, 1])

    def test_order_no_trained_then_range_then_occupied(self):
        a = self.a
        self.assertEqual(self.reason(0, deploy("soldier", 99, 99)), "no_trained_unit")
        a.trained[0]["soldier"] = 1
        self.assertEqual(self.reason(0, deploy("archer", 5, 5)), "no_trained_unit")
        self.assertEqual(self.reason(0, deploy("soldier", 10, 5)), "out_of_bounds")
        self.assertEqual(self.reason(0, deploy("soldier", 3, -1)), "out_of_bounds")
        self.assertEqual(self.reason(0, deploy("soldier", 1, 6)), "occupied")
        self.assertEqual(self.reason(0, deploy("soldier", 8, 2)), "occupied")    # 地形
        self.assertEqual(self.reason(0, deploy("soldier", 9, 5)), "ok")          # 出撃範囲は建設範囲より広い
        self.assertEqual(a.trained[0]["soldier"], 0)

    def test_units_may_overlap_on_deploy(self):
        a = self.a
        a.trained[0]["soldier"] = 2
        self.assertEqual(self.reason(0, deploy("soldier", 5, 5)), "ok")
        self.assertEqual(self.reason(0, deploy("soldier", 5, 5)), "ok")


class TestMalformed(Base):
    CASES = [5, None, "build", {"action": "fly"}, {}, {"action": "build", "building": "castle", "x": 1, "y": 1},
             {"action": "build", "building": "castle"}, {"action": "build", "building": "tower"},
             {"action": "build", "building": "tower", "x": "1", "y": 2}, {"action": "upgrade"},
             {"action": "upgrade", "building_id": "a"}, {"action": "train"}, {"action": "train", "unit": "dragon"},
             {"action": "deploy", "unit": "dragon", "x": 1, "y": 1}, {"action": "deploy", "unit": "soldier"},
             {"action": "deploy", "unit": "archer", "x": 1.5, "y": 2}]

    def test_reasons_follow_mock_rules(self):
        for action in self.CASES:
            mine, theirs = Arena("basic"), mock_engine.ClashArena(mock_engine.SCENARIOS["basic"])
            mine.act(0, copy.deepcopy(action))
            theirs.act(0, copy.deepcopy(action))
            self.assertEqual(mine.actions[-1], theirs.actions[-1], action)
            self.assertEqual(mine.events[-1], theirs.events[-1], action)

    def test_non_dict_is_recorded_as_wait(self):
        self.a.act(1, 42)
        self.assertEqual(self.last(), {"tick": 0, "player": 1, "action": {"action": "wait"}, "valid": False,
                                       "reason": "unknown_action"})

    def test_wait_is_valid_and_silent(self):
        self.a.act(0, {"action": "wait"})
        self.assertEqual(self.last()["reason"], "ok")
        self.assertEqual(self.a.events, [])


class TestVocabularyAndProvenance(unittest.TestCase):
    def play(self, provenance):
        a = Arena("basic", provenance=provenance)
        a.money = [5000, 5000]
        seq = [(0, build("barracks", 3, 3)), (0, upgrade(3)), (0, train("soldier")), (0, build("tower", 99, 0)),
               (1, {"action": "nope"}), (0, deploy("soldier", 5, 5)), (1, deploy("soldier", 15, 5)),
               (1, build("wall", 17, 1)), (1, upgrade(1)), (1, upgrade(2)), (1, train("archer")),
               (0, build("tower", 1, 6)), (0, upgrade(3)), (0, upgrade(3)), (0, {"action": "wait"})]
        a.trained[0]["soldier"] = 1
        for p, act in seq:
            a.act(p, act)
        return a

    def test_reasons_only_from_contract(self):
        a = self.play(False)
        reasons = {r["reason"] for r in a.actions if not r["valid"]}
        self.assertTrue(reasons <= set(INVALID_REASONS), reasons)
        self.assertGreaterEqual(len(reasons), 4)
        for ev in a.events:
            self.assertEqual(validate_event(ev, "clash"), [], ev)

    def test_provenance_causes(self):
        on, off = self.play(True), self.play(False)
        for ev in on.events:
            self.assertEqual(validate_event(ev, "clash"), [], ev)
        stripped = [{k: v for k, v in ev.items() if k != "cause"} for ev in on.events]
        self.assertEqual(stripped, off.events)
        causes = [(ev["event"], ev["cause"]) for ev in on.events]
        self.assertEqual(causes[:3], [("build", {"action_seq": 0, "building_id": 3}),
                                      ("upgrade", {"action_seq": 1, "building_id": 3}),
                                      ("train", {"action_seq": 2})])
        self.assertIn(("invalid_action", {"action_seq": 3}), causes)
        self.assertIn(("deploy", {"action_seq": 5, "unit_id": 4}), causes)
        self.assertEqual(on.units[0].origin, 5)
        self.assertEqual(on.buildings[2].origin, 0)
        self.assertEqual(on.queues[0].entries[0].origin, 2)

    def test_map_version_bumps_on_valid_build_and_upgrade_only(self):
        a = self.play(False)
        valid = [r for r in a.actions if r["valid"] and r["action"]["action"] in ("build", "upgrade")]
        self.assertEqual(a.map_version, len(valid))


if __name__ == "__main__":
    unittest.main()
