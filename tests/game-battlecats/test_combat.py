"""1tick の戦闘の規則のテスト(要件 2.1〜2.5, 3.1, 6.2, 6.5、設計 Combat)。

ユニット性能はバランス調整(4.2)で変わりうるので、値は rules.UNITS から読む。
攻撃の待ち値を tick の初めに1減らすのは Arena の役目なので、複数 tick のテストではここで減らす。
"""
import random
import unittest

import helpers  # noqa: F401  sys.path の設定

from battlecats_engine import rules  # noqa: E402
from battlecats_engine.combat import CombatRecord, UnitState, resolve_tick  # noqa: E402

U = rules.UNITS
L = rules.LANE_LENGTH


def unit(uid, owner, kind, pos, hp=None, wait=0):
    return UnitState(id=uid, owner=owner, type=kind, position=pos,
                     hp=U[kind].hp if hp is None else hp, attack_wait=wait)


def bases(hp=1000):
    return [hp, hp]


def cool(units):
    for u in units:
        u.attack_wait = max(0, u.attack_wait - 1)


def spread(kind):
    return int(U[kind].attack * rules.DAMAGE_SPREAD)


def kinds(records):
    return [r.kind for r in records]


class TestMovement(unittest.TestCase):
    def test_out_of_range_moves_by_speed_toward_enemy_base(self):
        a = unit(1, 0, "swordsman", 10)
        b = unit(2, 1, "shield", 80)
        recs = resolve_tick([a, b], bases(), random.Random(0))
        self.assertEqual(recs, [])
        self.assertEqual(a.position, 10 + U["swordsman"].speed)
        self.assertEqual(b.position, 80 - U["shield"].speed)

    def test_does_not_pass_stationary_enemy(self):
        # 敵は自分の射程内に別の敵がいて止まっている(待ち中で攻撃しない)
        a = unit(1, 0, "swordsman", 10)
        e = unit(2, 1, "shield", 11, wait=5)
        s = unit(3, 0, "shield", 12, wait=5)  # e の射程内に入れておき、e を止める
        # a から見て最も近い前方の敵は e(位置11)。a は射程内なので止まる
        resolve_tick([a, e, s], bases(), random.Random(0))
        self.assertEqual(a.position, 10)
        # 射程外から近づくとき、敵の手前1で止まる
        a2 = unit(1, 0, "swordsman", 20)
        e2 = unit(2, 1, "shield", 20 + U["swordsman"].range + 1, wait=5)
        blocker = unit(3, 0, "shield", e2.position + 1, wait=5)
        resolve_tick([a2, e2, blocker], bases(), random.Random(0))
        self.assertLessEqual(a2.position, e2.position - 1)
        self.assertEqual(a2.position, min(20 + U["swordsman"].speed, e2.position - 1))

    def test_facing_units_never_cross(self):
        for gap in range(2, 12):
            for k0 in U:
                for k1 in U:
                    a = unit(1, 0, k0, 40)
                    b = unit(2, 1, k1, 40 + gap)
                    us = [a, b]
                    for _ in range(gap + 2):
                        before = (a.position, b.position)
                        resolve_tick(us, bases(), random.Random(0))
                        cool(us)
                        if a.hp <= 0 or b.hp <= 0 or a not in us or b not in us:
                            break
                        self.assertLessEqual(a.position, b.position, (gap, k0, k1, before))
                    # 最終的には互いが射程に入って戦っている
                    self.assertLessEqual(abs(b.position - a.position), max(U[k0].range, U[k1].range),
                                         (gap, k0, k1))

    def test_symmetric_movement(self):
        # 陣営を入れ替えた鏡像は鏡像の結果になる(移動に陣営の順の有利が無い)
        a = unit(1, 0, "swordsman", 40)
        b = unit(2, 1, "swordsman", 43)
        resolve_tick([a, b], bases(), random.Random(0))
        a2 = unit(1, 1, "swordsman", L - 40)
        b2 = unit(2, 0, "swordsman", L - 43)
        resolve_tick([a2, b2], bases(), random.Random(0))
        self.assertEqual((a.position, b.position), (L - a2.position, L - b2.position))

    def test_does_not_go_past_enemy_base(self):
        a = unit(1, 0, "swordsman", L - 1, wait=5)
        resolve_tick([a], bases(), random.Random(0))
        self.assertEqual(a.position, L - 1)  # 基地が射程内なので止まる
        b = unit(2, 1, "shield", 1)
        b.attack_wait = 5
        resolve_tick([b], bases(), random.Random(0))
        self.assertGreaterEqual(b.position, 0)
        far = unit(3, 0, "swordsman", L - U["swordsman"].range - 1)
        for _ in range(5):
            resolve_tick([far], bases(), random.Random(0))
            far.attack_wait = 5
            self.assertLessEqual(far.position, L)

    def test_allies_may_overlap(self):
        a = unit(1, 0, "shield", 10)
        b = unit(2, 0, "shield", 10)
        resolve_tick([a, b], bases(), random.Random(0))
        self.assertEqual(a.position, b.position)


class TestUnitAttack(unittest.TestCase):
    def test_in_range_stops_and_attacks(self):
        a = unit(1, 0, "swordsman", 50)
        b = unit(2, 1, "shield", 51, wait=5)
        recs = resolve_tick([a, b], bases(), random.Random(0))
        self.assertEqual(a.position, 50)
        self.assertEqual(kinds(recs), ["hit"])
        r = recs[0]
        self.assertIs(r.attacker, a)
        self.assertIs(r.target, b)
        self.assertEqual(r.target_player, 1)
        self.assertEqual(b.hp, U["shield"].hp - r.damage)
        self.assertEqual(a.attack_wait, U["swordsman"].attack_interval)

    def test_waiting_unit_in_range_stops_without_attacking(self):
        a = unit(1, 0, "swordsman", 50, wait=1)
        b = unit(2, 1, "shield", 51, wait=5)
        recs = resolve_tick([a, b], bases(), random.Random(0))
        self.assertEqual(recs, [])
        self.assertEqual(a.position, 50)

    def test_attacks_every_interval(self):
        a = unit(1, 0, "swordsman", 50)
        b = unit(2, 1, "shield", 51, hp=10 ** 6, wait=10 ** 6)
        us = [a, b]
        hits = []
        for t in range(12):
            cool(us)
            b.attack_wait = 10 ** 6
            if any(r.kind == "hit" for r in resolve_tick(us, bases(), random.Random(t))):
                hits.append(t)
        iv = U["swordsman"].attack_interval
        self.assertEqual(hits, list(range(0, 12, iv)))

    def test_nearest_enemy_and_tie_by_smaller_id(self):
        r = U["archer"].range
        a = unit(1, 0, "archer", 50)
        far = unit(2, 1, "shield", 50 + r, wait=9)
        near = unit(3, 1, "shield", 50 + r - 1, wait=9)
        recs = resolve_tick([a, far, near], bases(), random.Random(0))
        self.assertIs(recs[0].target, near)
        # 同距離(前後両側)なら ID の小さい方
        a = unit(1, 0, "archer", 50)
        hi = unit(5, 1, "shield", 52, wait=9)
        lo = unit(4, 1, "shield", 48, wait=9)
        recs = resolve_tick([a, lo, hi], bases(), random.Random(0))
        self.assertIs(recs[0].target, lo)

    def test_enemy_unit_has_priority_over_base(self):
        a = unit(1, 0, "swordsman", L - 1)
        b = unit(2, 1, "swordsman", L - 1, wait=9)
        recs = resolve_tick([a, b], bases(), random.Random(0))
        self.assertEqual(kinds(recs), ["hit"])

    def test_real_damage_capped_by_remaining_hp_and_killer_recorded(self):
        a = unit(1, 0, "swordsman", 50)
        b = unit(2, 1, "shield", 51, hp=3, wait=9)
        us = [a, b]
        recs = resolve_tick(us, bases(), random.Random(0))
        self.assertEqual(kinds(recs), ["hit", "death"])
        self.assertEqual(recs[0].damage, 3)
        d = recs[1]
        self.assertIs(d.attacker, a)
        self.assertIs(d.target, b)
        self.assertEqual(d.target_player, 1)
        self.assertEqual(d.damage, 0)
        self.assertIsNone(d.base_hp_after)
        self.assertEqual(us, [a])

    def test_overkill_followup_hits_are_zero_and_first_killer_counts(self):
        t = unit(9, 1, "shield", 51, hp=1, wait=9)
        a1 = unit(1, 0, "swordsman", 50)
        a2 = unit(2, 0, "swordsman", 50)
        us = [a1, a2, t]
        recs = resolve_tick(us, bases(), random.Random(0))
        self.assertEqual(kinds(recs), ["hit", "hit", "death"])
        self.assertEqual([r.damage for r in recs[:2]], [1, 0])
        self.assertIs(recs[2].attacker, a1)
        self.assertEqual(us, [a1, a2])


class TestSimultaneous(unittest.TestCase):
    def test_mutual_kill(self):
        a = unit(1, 0, "swordsman", 50, hp=1)
        b = unit(2, 1, "swordsman", 51, hp=1)
        us = [a, b]
        recs = resolve_tick(us, bases(), random.Random(0))
        self.assertEqual(kinds(recs), ["hit", "hit", "death", "death"])
        self.assertEqual([r.target for r in recs[2:]], [a, b])
        self.assertEqual([r.attacker for r in recs[2:]], [b, a])
        self.assertEqual(us, [])

    def test_dying_unit_still_attacks_with_tick_start_state(self):
        # ID の小さい方に倒されるユニットも、開始時の状態で計画した攻撃を行う
        for first_owner in (0, 1):
            a = unit(1, first_owner, "swordsman", 50, hp=1)
            b = unit(2, 1 - first_owner, "shield", 51, hp=1)
            recs = resolve_tick([a, b], bases(), random.Random(0))
            self.assertEqual(sorted(r.kind for r in recs).count("death"), 2, first_owner)

    def test_target_chosen_from_tick_start_state(self):
        # 近い敵が同じ tick に倒されても、計画済みの攻撃先は変わらない(実ダメージ0)
        r = U["archer"].range
        killer = unit(1, 0, "swordsman", 50)
        archer = unit(2, 0, "archer", 51 - r + 1)
        weak = unit(3, 1, "shield", 51, hp=1, wait=9)
        other = unit(4, 1, "shield", 52, wait=9)
        recs = resolve_tick([killer, archer, weak, other], bases(), random.Random(0))
        hit2 = [x for x in recs if x.kind == "hit" and x.attacker is archer][0]
        self.assertIs(hit2.target, weak)
        self.assertEqual(hit2.damage, 0)


class TestBaseAttack(unittest.TestCase):
    def test_attacks_base_when_in_range_and_no_enemy(self):
        a = unit(1, 0, "swordsman", L - U["swordsman"].range)
        bhp = bases(1000)
        recs = resolve_tick([a], bhp, random.Random(0))
        self.assertEqual(kinds(recs), ["base_hit"])
        r = recs[0]
        self.assertIs(r.attacker, a)
        self.assertIsNone(r.target)
        self.assertEqual(r.target_player, 1)
        self.assertEqual(bhp, [1000, 1000 - r.damage])
        self.assertEqual(r.base_hp_after, bhp[1])
        self.assertEqual(a.position, L - U["swordsman"].range)
        b = unit(2, 1, "archer", U["archer"].range)
        recs = resolve_tick([b], bhp, random.Random(0))
        self.assertEqual((recs[0].kind, recs[0].target_player), ("base_hit", 0))

    def test_base_hp_never_below_zero(self):
        a = unit(1, 0, "swordsman", L - 1)
        b = unit(2, 0, "swordsman", L - 1)
        bhp = [1000, 1]
        recs = resolve_tick([a, b], bhp, random.Random(0))
        self.assertEqual(bhp[1], 0)
        self.assertEqual([r.damage for r in recs], [1, 0])
        self.assertEqual([r.base_hp_after for r in recs], [0, 0])


class TestDamageAndRandom(unittest.TestCase):
    def test_damage_within_spread_min_one(self):
        for kind in U:
            lo = max(1, U[kind].attack - spread(kind))
            hi = U[kind].attack + spread(kind)
            seen = set()
            for seed in range(200):
                a = unit(1, 0, kind, 50)
                t = unit(2, 1, "shield", 51, hp=10 ** 6, wait=9)
                recs = resolve_tick([a, t], bases(), random.Random(seed))
                seen.add(recs[0].damage)
            self.assertTrue(min(seen) >= lo and max(seen) <= hi, (kind, seen))
            if spread(kind) > 0:
                self.assertGreater(len(seen), 1, kind)

    def _scene(self):
        return [unit(1, 0, "swordsman", 50), unit(2, 0, "archer", 45), unit(3, 1, "shield", 51),
                unit(4, 1, "archer", 55), unit(5, 0, "swordsman", L - 1)]

    def test_same_rng_state_same_result_and_consumption(self):
        r1, r2 = random.Random(42), random.Random(42)
        u1, u2 = self._scene(), self._scene()
        b1, b2 = bases(), bases()
        recs1 = resolve_tick(u1, b1, r1)
        recs2 = resolve_tick(u2, b2, r2)
        self.assertEqual(recs1, recs2)
        self.assertEqual(u1, u2)
        self.assertEqual(b1, b2)
        self.assertEqual(r1.getstate(), r2.getstate())

    def test_draws_once_per_attacking_unit_in_id_order(self):
        rng = random.Random(7)
        recs = resolve_tick(self._scene(), bases(), rng)
        attackers = [r for r in recs if r.kind in ("hit", "base_hit")]
        self.assertEqual([r.attacker.id for r in attackers], sorted(r.attacker.id for r in attackers))
        ref = random.Random(7)
        expected = []
        for r in attackers:
            atk = U[r.attacker.type].attack
            s = int(atk * rules.DAMAGE_SPREAD)
            expected.append(max(1, atk + ref.randint(-s, s)))
        self.assertEqual(rng.getstate(), ref.getstate())
        for r, dmg in zip(attackers, expected):
            if r.kind == "hit" and r.target.hp > 0:
                self.assertEqual(r.damage, dmg)

    def test_no_attack_no_draw(self):
        rng = random.Random(3)
        state = rng.getstate()
        resolve_tick([unit(1, 0, "swordsman", 10), unit(2, 1, "swordsman", 90)], bases(), rng)
        self.assertEqual(rng.getstate(), state)

    def test_record_is_frozen(self):
        recs = resolve_tick([unit(1, 0, "swordsman", L - 1)], bases(), random.Random(0))
        self.assertIsInstance(recs[0], CombatRecord)
        with self.assertRaises(Exception):
            recs[0].damage = 5



def step_arena(provenance=False):
    """向かい合う剣士2体(ID1: 陣営0、ID2: 陣営1)と、基地の前の弓兵(ID3: 陣営0)を置いた Arena。"""
    import dataclasses
    from battlecats_engine.arena import Arena
    a = Arena(dataclasses.replace(rules.SCENARIOS["basic"], base_hp=1000), provenance=provenance)
    a.units += [UnitState(id=1, owner=0, type="swordsman", position=50, hp=1, origin=4),
                UnitState(id=2, owner=1, type="swordsman", position=51, hp=U["swordsman"].hp, origin=5),
                UnitState(id=3, owner=0, type="archer", position=L - 1, hp=U["archer"].hp, origin=6)]
    a.next_id = 4
    return a


class TestArenaStep(unittest.TestCase):
    """Arena.step が戦闘の記録を契約のイベントに変換する(要件 6.1, 6.2、設計 Arena のイベント表)。"""

    def test_events_carry_attacker_and_target_ids(self):
        from arena_interface.validate import validate_event
        a = step_arena()
        a.step()
        evs = {(e["event"], e.get("id")): e for e in a.events}
        hit = evs[("hit", 2)]
        self.assertEqual({k: hit[k] for k in ("tick", "player", "target_player", "unit", "target", "target_id")},
                         {"tick": 1, "player": 1, "target_player": 0, "unit": "swordsman", "target": "swordsman",
                          "target_id": 1})
        self.assertEqual(hit["damage"], 1)  # 実ダメージは残りHPまで
        base = evs[("base_hit", 3)]
        self.assertEqual((base["player"], base["target_player"], base["hp"]), (0, 1, a.base_hp[1]))
        self.assertEqual(base["damage"], 1000 - a.base_hp[1])
        death = evs[("death", 1)]
        self.assertEqual((death["player"], death["unit"], death["killer_id"]), (0, "swordsman", 2))
        self.assertEqual([u.id for u in a.units], [2, 3])
        for e in a.events:
            self.assertEqual(validate_event(e), [], e)
            self.assertNotIn("cause", e)

    def test_record_order_is_attacks_then_deaths(self):
        a = step_arena()
        a.step()
        names = [e["event"] for e in a.events]
        self.assertEqual(names[-1], "death")
        self.assertLess(max(i for i, n in enumerate(names) if n in ("hit", "base_hit")), names.index("death"))

    def test_provenance_links_to_attacker_origin(self):
        a = step_arena(provenance=True)
        a.step()
        by = {(e["event"], e.get("id")): e["cause"] for e in a.events}
        self.assertEqual(by[("hit", 2)], {"action_seq": 5, "unit_id": 2})
        self.assertEqual(by[("base_hit", 3)], {"action_seq": 6, "unit_id": 3})
        self.assertEqual(by[("death", 1)], {"action_seq": 5, "unit_id": 2})  # 撃破者の由来

    def test_attack_wait_counts_down_at_tick_start(self):
        a = step_arena()
        a.units = [a.units[2]]  # 弓兵だけ
        hits = []
        for _ in range(2 * U["archer"].attack_interval):
            n = len(a.events)
            a.step()
            hits.append(any(e["event"] == "base_hit" for e in a.events[n:]))
        k = U["archer"].attack_interval
        self.assertEqual(hits, ([True] + [False] * (k - 1)) * 2)

    def test_same_seed_same_events(self):
        runs = []
        for _ in range(2):
            a = step_arena()
            for _ in range(20):
                a.step()
            runs.append((a.events, a.base_hp, a.rng.getstate()))
        self.assertEqual(runs[0], runs[1])

if __name__ == "__main__":
    unittest.main()
