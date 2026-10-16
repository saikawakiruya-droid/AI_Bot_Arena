"""1tick の戦闘と移動のテスト(要件 5.1〜5.7, 6.1〜6.5, 8.1, 11.1, 11.2, 11.5、設計 Combat・Arena)。

目標の優先・同時解決・壁の破壊・移動・撃破と破壊・防衛塔・揺らぎ・決定性・左右対称。
待ちの減少は呼び出し側(Arena)の役目なので、ここでは combat.tick_waits で同じことをする。
TestArenaStep は Arena.step の1tick の順序と、戦闘の記録から契約のイベント(由来つき)への変換を確かめる。
"""
import copy
import random
import unittest
from unittest import mock

import helpers  # sys.path の設定
from helpers import board, building, mirror_building, mirror_unit, place_unit, skirmish, unit

from clash_engine import combat, rules  # noqa: E402
from clash_engine.arena import Arena  # noqa: E402


def run(w, rng, n=1):
    """n tick 分(待ちの減少 → 戦闘)を回し、記録をまとめて返す。"""
    out = []
    for _ in range(n):
        combat.tick_waits(w)
        out += combat.resolve_tick(w, rng)
    return out


def hits(records, attacker_id=None):
    return [r for r in records if r.kind == "hit" and (attacker_id is None or r.attacker_id == attacker_id)]


def lane(units=(), buildings=(), width=10, obstacles=()):
    """高さ1の細い盤面(地形なしのシナリオを元にする)。"""
    return board("short", units, buildings, width=width, height=1, obstacles=obstacles)


class TestTargetSelection(unittest.TestCase):
    def test_enemy_unit_in_range_has_priority_over_buildings(self):
        w = board("short", [unit(1, 0, "soldier", 5, 5), unit(2, 1, "soldier", 6, 5, hp=500)],
                  [building(3, 1, "mine", 5, 6)])
        rs = hits(combat.resolve_tick(w, random.Random(1)), 1)
        self.assertEqual(len(rs), 1)
        self.assertEqual((rs[0].target_id, rs[0].target_kind), (2, "unit"))

    def test_nearest_enemy_unit_in_range(self):
        w = board("short", [unit(1, 0, "archer", 5, 5), unit(2, 1, "soldier", 8, 5, hp=500),
                            unit(3, 1, "soldier", 6, 5, hp=500)])
        rs = hits(combat.resolve_tick(w, random.Random(1)), 1)
        self.assertEqual(rs[0].target_id, 3)

    def test_soldier_prefers_tower(self):
        w = board("short", [unit(1, 0, "soldier", 2, 2)],
                  [building(2, 1, "mine", 4, 2), building(3, 1, "tower", 15, 9)])
        combat.resolve_tick(w, random.Random(1))
        self.assertEqual(w.units[0].target_id, 3)

    def test_soldier_without_tower_takes_nearest_building(self):
        w = board("short", [unit(1, 0, "soldier", 2, 2)],
                  [building(2, 1, "town_hall", 18, 6), building(3, 1, "mine", 6, 2)])
        combat.resolve_tick(w, random.Random(1))
        self.assertEqual(w.units[0].target_id, 3)

    def test_archer_takes_nearest_building_not_wall(self):
        w = board("short", [unit(1, 0, "archer", 2, 2)],
                  [building(2, 1, "wall", 7, 2), building(3, 1, "tower", 12, 2), building(4, 1, "mine", 9, 2)])
        combat.resolve_tick(w, random.Random(1))
        self.assertEqual(w.units[0].target_id, 4)

    def test_walls_only_means_no_target_and_no_move(self):
        w = board("short", [unit(1, 0, "soldier", 2, 2)], [building(2, 1, "wall", 7, 2)])
        rs = run(w, random.Random(1), 5)
        self.assertEqual(rs, [])
        self.assertEqual((w.units[0].x, w.units[0].y, w.units[0].target_id), (2, 2, None))

    def test_building_in_range_is_attacked(self):
        w = board("short", [unit(1, 0, "archer", 5, 5)], [building(2, 1, "mine", 8, 5)])
        rs = hits(combat.resolve_tick(w, random.Random(1)), 1)
        self.assertEqual((rs[0].target_id, rs[0].target_kind, rs[0].target_type), (2, "building", "mine"))
        self.assertEqual((w.units[0].x, w.units[0].y), (5, 5))

    def test_attack_interval(self):
        w = board("short", [unit(1, 0, "soldier", 5, 5)], [building(2, 1, "mine", 6, 5, level=3)])
        ticks = []
        for t in range(1, 8):
            combat.tick_waits(w)
            if hits(combat.resolve_tick(w, random.Random(t)), 1):
                ticks.append(t)
        self.assertEqual(ticks, [1, 3, 5, 7])


class TestMovement(unittest.TestCase):
    def test_moves_one_cell_every_move_every_ticks(self):
        w = lane([unit(1, 0, "soldier", 0, 0)], [building(2, 1, "mine", 9, 0)])
        xs = []
        for _ in range(6):
            run(w, random.Random(1))
            xs.append(w.units[0].x)
        self.assertEqual(rules.UNITS["soldier"].move_every, 2)
        self.assertEqual(xs, [1, 1, 2, 2, 3, 3])

    def test_stops_when_target_comes_into_range(self):
        w = lane([unit(1, 0, "archer", 0, 0)], [building(2, 1, "mine", 9, 0, level=3)])
        rs = run(w, random.Random(1), 20)
        self.assertEqual(w.units[0].x, 9 - rules.UNITS["archer"].range)
        self.assertTrue(hits(rs, 1))

    def test_walks_around_obstacles(self):
        # 地形の (4,1)〜(4,3) と反転した (5,1)〜(5,3) を回り込む
        w = board("short", [unit(1, 0, "soldier", 2, 2)], [building(2, 1, "mine", 8, 2)],
                  width=10, height=5, obstacles=((4, 1), (4, 2), (4, 3)))
        seen = set()
        for _ in range(40):
            run(w, random.Random(1))
            seen.add((w.units[0].x, w.units[0].y))
        self.assertFalse(seen & {(4, 1), (4, 2), (4, 3), (5, 1), (5, 2), (5, 3)})
        u = w.units[0]
        self.assertEqual(abs(u.x - 8) + abs(u.y - 2), 1)   # 射程に入って止まる

    def test_attacks_enemy_building_on_next_cell_and_moves_on_after_break(self):
        w = lane([unit(1, 0, "soldier", 2, 0)], [building(2, 1, "wall", 4, 0), building(3, 1, "mine", 9, 0)])
        rs = run(w, random.Random(1), 4)
        self.assertEqual(w.units[0].x, 3)
        self.assertEqual(w.units[0].target_id, 3)
        self.assertEqual({r.target_id for r in hits(rs, 1)}, {2})
        v0 = w.map_version
        rs = run(w, random.Random(2), 60)
        destroyed = [r for r in rs if r.kind == "destroyed"]
        self.assertEqual([(r.target_id, r.attacker_id) for r in destroyed][:1], [(2, 1)])
        self.assertGreater(w.map_version, v0)
        self.assertNotIn(2, [b.id for b in w.buildings])
        self.assertEqual(w.units[0].x, 8)
        self.assertIn(3, {r.target_id for r in hits(rs, 1)})

    def test_retargets_after_target_destroyed(self):
        w = lane([unit(1, 0, "soldier", 4, 0)], [building(2, 1, "mine", 5, 0, hp=1), building(3, 1, "mine", 9, 0)])
        rs = run(w, random.Random(1))
        self.assertEqual([r.kind for r in rs], ["hit", "destroyed"])
        self.assertEqual([b.id for b in w.buildings], [3])
        run(w, random.Random(1))
        self.assertEqual(w.units[0].target_id, 3)

    def test_no_path_means_no_move(self):
        w = lane([unit(1, 0, "soldier", 0, 0)], [building(2, 1, "mine", 9, 0)], obstacles=((4, 0),))
        rs = run(w, random.Random(1), 10)
        self.assertEqual(rs, [])
        self.assertEqual(w.units[0].x, 0)
        self.assertEqual(w.units[0].target_id, 2)

    def test_passes_own_buildings_and_overlaps_allies(self):
        w = lane([unit(1, 0, "soldier", 0, 0), unit(2, 0, "soldier", 0, 0)],
                 [building(3, 0, "wall", 2, 0), building(4, 1, "mine", 9, 0)])
        seen = set()
        for _ in range(8):
            run(w, random.Random(1))
            seen.add(w.units[0].x)
            self.assertEqual((w.units[0].x, w.units[0].y), (w.units[1].x, w.units[1].y))
        self.assertIn(2, seen)
        self.assertEqual(w.units[0].x, 4)
        self.assertEqual([b.id for b in w.buildings], [3, 4])

    def test_path_rebuilt_only_when_target_or_map_version_changes(self):
        w = lane([unit(1, 0, "soldier", 0, 0)], [building(2, 1, "mine", 9, 0)])
        real = combat.find_path
        with mock.patch.object(combat, "find_path", side_effect=real) as fp:
            run(w, random.Random(1), 6)
            self.assertEqual(fp.call_count, 1)
            w.map_version += 1
            run(w, random.Random(1), 3)
            self.assertEqual(fp.call_count, 2)


class TestTowerAndSimultaneity(unittest.TestCase):
    def test_tower_attacks_nearest_enemy_unit_in_range_every_interval(self):
        w = lane([unit(1, 0, "soldier", 0, 0, hp=900), unit(2, 0, "soldier", 2, 0, hp=900)],
                 [building(3, 1, "tower", 6, 0), building(4, 1, "mine", 9, 0, level=3)], width=10)
        w.units[0].move_wait = w.units[1].move_wait = 99
        ticks = []
        for t in range(1, 8):
            combat.tick_waits(w)
            for u in w.units:
                u.move_wait = 99
            rs = hits(combat.resolve_tick(w, random.Random(t)), 3)
            if rs:
                ticks.append(t)
                self.assertEqual((rs[0].target_id, rs[0].attacker_kind, rs[0].attacker_type), (2, "building", "tower"))
        self.assertEqual(ticks, [1, 3, 5, 7])

    def test_tower_damage_uses_level_attack(self):
        w = lane([unit(1, 0, "soldier", 4, 0, hp=900)], [building(2, 1, "tower", 6, 0, level=3)])
        with mock.patch.object(rules, "DAMAGE_SPREAD", 0):
            rs = hits(combat.resolve_tick(w, random.Random(1)), 2)
        self.assertEqual(rs[0].damage, rules.BUILDINGS["tower"].levels[2].attack)

    def test_simultaneous_resolution_mutual_kill(self):
        w = lane([unit(1, 0, "soldier", 4, 0, hp=1), unit(2, 1, "soldier", 5, 0, hp=1)])
        rs = combat.resolve_tick(w, random.Random(1))
        self.assertEqual([(r.kind, r.attacker_id, r.target_id) for r in rs],
                         [("hit", 1, 2), ("hit", 2, 1), ("death", 2, 1), ("death", 1, 2)])
        self.assertEqual(w.units, [])

    def test_damage_capped_by_remaining_hp_and_killer_recorded(self):
        w = lane([unit(1, 0, "soldier", 4, 0), unit(2, 0, "soldier", 4, 0), unit(3, 1, "soldier", 5, 0, hp=3)])
        w.units[2].attack_wait = 5
        rs = combat.resolve_tick(w, random.Random(1))
        hs = hits(rs)
        self.assertEqual([(r.attacker_id, r.damage) for r in hs], [(1, 3), (2, 0)])
        death = [r for r in rs if r.kind == "death"]
        self.assertEqual([(r.target_id, r.attacker_id, r.attacker_owner, r.damage) for r in death], [(3, 1, 0, 0)])
        self.assertEqual(death[0].target_type, "soldier")

    def test_hp_never_negative_and_town_hall_stays_at_zero(self):
        w = lane([unit(1, 0, "soldier", 4, 0)], [building(2, 1, "town_hall", 5, 0, hp=2)])
        v0 = w.map_version
        rs = combat.resolve_tick(w, random.Random(1))
        self.assertEqual(hits(rs)[0].damage, 2)
        self.assertEqual([(r.kind, r.target_id, r.attacker_id) for r in rs if r.kind == "destroyed"], [("destroyed", 2, 1)])
        self.assertEqual([(b.id, b.hp) for b in w.buildings], [(2, 0)])
        self.assertEqual(w.map_version, v0 + 1)

    def test_destroyed_building_frees_cell(self):
        w = lane([unit(1, 0, "soldier", 3, 0)], [building(2, 1, "wall", 4, 0, hp=1), building(3, 1, "mine", 9, 0)])
        combat.resolve_tick(w, random.Random(1))
        self.assertEqual([b.id for b in w.buildings], [3])
        run(w, random.Random(1), 4)
        self.assertGreaterEqual(w.units[0].x, 4)

    def test_record_carries_attacker_origin(self):
        w = lane([unit(1, 0, "soldier", 4, 0, origin=7)], [building(2, 1, "mine", 5, 0, origin=3)])
        r = hits(combat.resolve_tick(w, random.Random(1)))[0]
        self.assertEqual((r.attacker_origin, r.attacker_kind, r.attacker_type, r.target_owner), (7, "unit", "soldier", 1))


class TestRandomness(unittest.TestCase):
    def test_damage_within_spread_and_at_least_one(self):
        rng = random.Random(5)
        for attack in (1, 9, 10, 12, 18):
            s = int(attack * rules.DAMAGE_SPREAD)
            vals = {combat.roll_damage(attack, rng) for _ in range(300)}
            self.assertTrue(all(max(1, attack - s) <= v <= attack + s for v in vals), (attack, vals))
            if s:
                self.assertGreater(len(vals), 1)
        with mock.patch.object(rules, "DAMAGE_SPREAD", 1.0):
            self.assertEqual(min(combat.roll_damage(2, rng) for _ in range(300)), 1)

    def test_same_rng_state_same_result_and_consumption(self):
        w = board("basic", [unit(1, 0, "soldier", 6, 5), unit(2, 0, "archer", 7, 6), unit(3, 1, "soldier", 9, 5),
                            unit(4, 1, "archer", 12, 6)],
                  [building(5, 0, "tower", 5, 6), building(6, 1, "tower", 13, 5), building(7, 1, "town_hall", 18, 6)])
        w2 = copy.deepcopy(w)
        r1, r2 = random.Random(9), random.Random(9)
        self.assertEqual(run(w, r1, 30), run(w2, r2, 30))
        self.assertEqual(w.units, w2.units)
        self.assertEqual(w.buildings, w2.buildings)
        self.assertEqual(r1.getstate(), r2.getstate())

    def test_only_attackers_draw(self):
        w = lane([unit(1, 0, "soldier", 0, 0)], [building(2, 1, "mine", 9, 0)])
        r = random.Random(3)
        before = r.getstate()
        run(w, r, 3)
        self.assertEqual(r.getstate(), before)


class TestMirror(unittest.TestCase):
    def test_mirrored_board_gives_mirrored_targets_paths_and_moves(self):
        width = rules.SCENARIOS["basic"].width
        units = [unit(1, 0, "soldier", 4, 3), unit(2, 0, "archer", 3, 7), unit(3, 1, "soldier", 14, 5),
                 unit(4, 1, "archer", 15, 9), unit(5, 0, "soldier", 2, 6)]
        blds = [building(6, 0, "tower", 3, 5), building(7, 0, "town_hall", 1, 6), building(8, 1, "wall", 11, 6),
                building(9, 1, "wall", 11, 5), building(10, 1, "tower", 16, 4), building(11, 1, "mine", 17, 8),
                building(12, 1, "town_hall", 18, 6), building(13, 0, "mine", 2, 2)]
        a = board("basic", units, blds)
        b = board("basic", [mirror_unit(width, u) for u in units], [mirror_building(width, x) for x in blds])
        with mock.patch.object(rules, "DAMAGE_SPREAD", 0):
            for t in range(80):
                ra = run(a, random.Random(1))
                rb = run(b, random.Random(1))
                self.assertEqual([(r.kind, r.attacker_id, r.target_id, r.damage, r.attacker_owner) for r in ra],
                                 [(r.kind, r.attacker_id, r.target_id, r.damage, 1 - r.attacker_owner) for r in rb], t)
                self.assertEqual([mirror_unit(width, u) for u in a.units], b.units, t)
                self.assertEqual([mirror_building(width, x) for x in a.buildings], b.buildings, t)


class TestArenaStep(unittest.TestCase):
    """Arena.step: 収入 → 訓練 → 待ち → 戦闘 → 撃破と破壊 → 移動 と、戦闘の記録のイベント化。"""

    def test_income_every_income_every_ticks_up_to_cap(self):
        a = Arena("basic")
        for _ in range(rules.INCOME_EVERY - 1):
            a.step()
        self.assertEqual(a.money, [300, 300])
        a.step()
        self.assertEqual(a.money, [300 + rules.START_INCOME] * 2)
        a.money = [rules.TOWN_HALL_LEVELS[0].money_cap - 1, rules.TOWN_HALL_LEVELS[0].money_cap + 50]
        for _ in range(rules.INCOME_EVERY):
            a.step()
        self.assertEqual(a.money, [rules.TOWN_HALL_LEVELS[0].money_cap, rules.TOWN_HALL_LEVELS[0].money_cap + 50])
        self.assertEqual(a.close("max_ticks")["money_earned"], [rules.START_INCOME + 1, rules.START_INCOME])

    def test_training_completes_into_trained(self):
        a = Arena("basic")
        a.act(0, {"action": "build", "building": "barracks", "x": 3, "y": 3})
        a.act(0, {"action": "train", "unit": "soldier"})
        for _ in range(rules.UNITS["soldier"].train_time - 1):
            a.step()
        self.assertEqual(a.trained[0]["soldier"], 0)
        a.step()
        self.assertEqual(a.trained[0]["soldier"], 1)
        self.assertEqual(len(a.queues[0]), 0)

    def test_waits_tick_down_before_combat(self):
        a = Arena("basic")
        th = a.town_hall(1)
        u = place_unit(a, 0, "soldier", th.x - 1, th.y)
        times = []
        for t in range(1, 7):
            n = len(a.events)
            a.step()
            if any(e["event"] == "hit" for e in a.events[n:]):
                times.append(t)
        self.assertEqual(times, [1, 3, 5])
        self.assertEqual(u.attack_wait, rules.UNITS["soldier"].attack_interval - 1)

    def test_unit_hits_building_event(self):
        a = Arena("basic")
        th = a.town_hall(1)
        u = place_unit(a, 0, "soldier", th.x - 1, th.y)
        a.step()
        (ev,) = [e for e in a.events if e["event"] == "hit"]
        self.assertEqual({k: ev[k] for k in ("tick", "player", "target_player", "target_id", "id", "attacker",
                                              "target", "unit")},
                         {"tick": 1, "player": 0, "target_player": 1, "target_id": th.id, "id": u.id,
                          "attacker": "unit", "target": "building", "unit": "soldier"})
        self.assertEqual(ev["damage"], 600 - th.hp)
        self.assertNotIn("building", ev)

    def test_tower_kills_unit_event(self):
        a = Arena("basic")
        a.money = [1000, 1000]
        a.act(1, {"action": "build", "building": "tower", "x": 12, "y": 6})
        tower = a.buildings[-1]
        u = place_unit(a, 0, "archer", 9, 6, hp=3)
        a.step()
        hit = next(e for e in a.events if e["event"] == "hit")
        self.assertEqual((hit["player"], hit["id"], hit["attacker"], hit["building"], hit["target"], hit["target_id"],
                          hit["damage"]), (1, tower.id, "building", "tower", "unit", u.id, 3))
        self.assertNotIn("unit", hit)
        death = next(e for e in a.events if e["event"] == "death")
        self.assertEqual({k: death[k] for k in ("player", "unit", "id", "killer_id")},
                         {"player": 0, "unit": "archer", "id": u.id, "killer_id": tower.id})
        self.assertEqual(a.units, [])

    def test_destroyed_event_names_destroyer_and_owner(self):
        a = Arena("basic")
        a.money = [1000, 1000]
        a.act(1, {"action": "build", "building": "mine", "x": 12, "y": 6})
        wall = a.buildings[-1]
        wall.hp = 2
        u = place_unit(a, 0, "soldier", 11, 6)
        a.step()
        ev = next(e for e in a.events if e["event"] == "destroyed")
        self.assertEqual({k: ev[k] for k in ("tick", "player", "building", "id", "owner", "killer_id")},
                         {"tick": 1, "player": 0, "building": "mine", "id": wall.id, "owner": 1, "killer_id": u.id})
        self.assertNotIn(wall, a.buildings)

    def test_event_order_hits_then_deaths_then_destroyed(self):
        a = skirmish()
        while not a.finished():
            a.step()
        order = {"hit": 0, "death": 1, "destroyed": 2}
        by_tick = {}
        for e in a.events:
            if e["event"] in order:
                by_tick.setdefault(e["tick"], []).append(order[e["event"]])
        for t, seq in by_tick.items():
            self.assertEqual(seq, sorted(seq), t)

    def test_provenance_causes_point_to_attacker_origin(self):
        a = skirmish(provenance=True)
        origin = {}
        for e in a.events:
            if e["event"] == "deploy":
                origin[("unit", e["id"])] = e["cause"]["action_seq"]
            if e["event"] == "build":
                origin[("building", e["id"])] = e["cause"]["action_seq"]
        while not a.finished():
            a.step()
        combat_events = [e for e in a.events if e["event"] in ("hit", "death", "destroyed")]
        self.assertTrue(any(e["event"] == "death" for e in combat_events))
        for e in combat_events:
            attacker = e["id"] if e["event"] == "hit" else e["killer_id"]
            kind = "unit" if ("unit_id" in e["cause"]) else "building"
            self.assertEqual(e["cause"][kind + "_id"], attacker, e)
            self.assertEqual(e["cause"]["action_seq"], origin[(kind, attacker)], e)
        self.assertTrue(all("cause" in e for e in a.events))

    def test_provenance_off_has_no_cause_and_same_rest(self):
        on, off = skirmish(provenance=True), skirmish()
        for a in (on, off):
            while not a.finished():
                a.step()
        self.assertFalse(any("cause" in e for e in off.events))
        self.assertEqual([{k: v for k, v in e.items() if k != "cause"} for e in on.events], off.events)
        self.assertEqual(on.states, off.states)


if __name__ == "__main__":
    unittest.main()
