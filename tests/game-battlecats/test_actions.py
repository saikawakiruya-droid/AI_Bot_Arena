"""行動の判定のテスト(要件 3.1, 4.1〜4.4, 4.6、設計 Arena)。

ルールの値はバランス調整で変わりうるので rules から読む。
"""
import dataclasses
import random
import unittest

import helpers  # noqa: F401  sys.path の設定

from arena_interface.validate import validate_event  # noqa: E402
from battlecats_engine import rules  # noqa: E402
from battlecats_engine.arena import Arena  # noqa: E402
from battlecats_engine.combat import UnitState  # noqa: E402

U = rules.UNITS


def arena(money=1000, provenance=False, **kw):
    sc = dataclasses.replace(rules.SCENARIOS["basic"], start_money=money, **kw)
    return Arena(sc, provenance=provenance)


def spawn(kind):
    return {"action": "spawn", "unit": kind}


UPGRADE = {"action": "upgrade_income"}


def fill_to_limit(a, player):
    for i in range(rules.UNIT_LIMIT):
        a.units.append(UnitState(id=1000 + i, owner=player, type="shield", position=10, hp=1))


class TestSpawn(unittest.TestCase):
    def test_valid_spawn_charges_cost_places_near_own_end_and_starts_cooldown(self):
        for player in (0, 1):
            for kind in U:
                with self.subTest(player=player, kind=kind):
                    a = arena()
                    a.act(player, spawn(kind))
                    self.assertEqual(a.money[player], 1000 - U[kind].cost)
                    self.assertEqual(a.money[1 - player], 1000)
                    self.assertEqual(len(a.units), 1)
                    u = a.units[0]
                    self.assertEqual((u.owner, u.type, u.hp), (player, kind, U[kind].hp))
                    if player == 0:
                        jitter = u.position - rules.SPAWN_OFFSET
                    else:
                        jitter = rules.LANE_LENGTH - rules.SPAWN_OFFSET - u.position
                    self.assertIn(jitter, range(rules.SPAWN_JITTER + 1))
                    self.assertEqual(a.observe(player)["spawn_cooldowns"][kind], U[kind].spawn_cooldown)
                    self.assertEqual((a.actions[-1]["valid"], a.actions[-1]["reason"]), (True, "ok"))
                    ev = a.events[-1]
                    self.assertEqual(ev["event"], "spawn")
                    self.assertEqual((ev["tick"], ev["player"], ev["unit"], ev["id"], ev["position"]),
                                     (0, player, kind, u.id, u.position))
                    self.assertEqual(validate_event(ev), [])

    def test_spawn_jitter_uses_the_seeded_rng_only(self):
        # 乱数はシナリオのシードから作る1本
        self.assertEqual(Arena(rules.SCENARIOS["basic"]).rng.getstate(),
                         random.Random(rules.SCENARIOS["basic"].seed).getstate())
        a = arena()
        expect = random.Random()
        expect.setstate(a.rng.getstate())
        a.act(0, spawn("swordsman"))
        a.act(1, spawn("swordsman"))
        self.assertEqual(a.units[0].position, rules.SPAWN_OFFSET + expect.randint(0, rules.SPAWN_JITTER))
        self.assertEqual(a.units[1].position,
                         rules.LANE_LENGTH - rules.SPAWN_OFFSET - expect.randint(0, rules.SPAWN_JITTER))
        self.assertEqual(a.rng.getstate(), expect.getstate())

    def test_unit_ids_are_unique_and_increasing(self):
        a = arena(money=10000)
        for kind in U:
            a.act(0, spawn(kind))
            a.act(1, spawn(kind))
        ids = [u.id for u in a.units]
        self.assertEqual(len(ids), 6)
        self.assertEqual(ids, sorted(set(ids)))

    def test_cooldown_rejects_with_remaining_ticks(self):
        a = arena()
        a.act(0, spawn("swordsman"))
        money = a.money[0]
        state = a.rng.getstate()
        a.act(0, spawn("swordsman"))
        self.assertEqual(a.money[0], money)
        self.assertEqual(len(a.units), 1)
        self.assertEqual(a.rng.getstate(), state)  # 拒否は乱数を使わない
        rec = a.actions[-1]
        self.assertEqual((rec["valid"], rec["reason"]), (False, "spawn_cooldown"))
        ev = a.events[-1]
        self.assertEqual((ev["event"], ev["player"], ev["reason"], ev["remaining"]),
                         ("invalid_action", 0, "spawn_cooldown", U["swordsman"].spawn_cooldown))
        self.assertEqual(validate_event(ev), [])
        # 別の種類・別の陣営には影響しない
        a.act(0, spawn("shield"))
        a.act(1, spawn("swordsman"))
        self.assertEqual(len(a.units), 3)

    def test_cooldown_counts_down_at_tick_start_and_expires(self):
        a = arena()
        cd = U["swordsman"].spawn_cooldown
        a.act(0, spawn("swordsman"))
        for i in range(cd - 1):
            a.start_tick()
            self.assertEqual(a.observe(0)["spawn_cooldowns"]["swordsman"], cd - 1 - i)
        a.act(0, spawn("swordsman"))
        self.assertEqual(a.events[-1]["remaining"], 1)
        a.start_tick()
        self.assertEqual(a.observe(0)["spawn_cooldowns"]["swordsman"], 0)
        a.act(0, spawn("swordsman"))
        self.assertTrue(a.actions[-1]["valid"])
        for _ in range(3 * cd):
            a.start_tick()
        self.assertEqual(a.observe(0)["spawn_cooldowns"], {k: 0 for k in U})

    def test_insufficient_money(self):
        a = arena(money=U["swordsman"].cost - 1)
        a.act(0, spawn("swordsman"))
        self.assertEqual(a.actions[-1]["reason"], "insufficient_money")
        self.assertEqual(a.money[0], U["swordsman"].cost - 1)
        self.assertEqual(a.units, [])
        self.assertEqual(a.observe(0)["spawn_cooldowns"]["swordsman"], 0)

    def test_money_checked_before_cooldown(self):
        a = arena(money=U["archer"].cost)
        a.act(0, spawn("archer"))
        a.act(0, spawn("archer"))
        self.assertEqual(a.actions[-1]["reason"], "insufficient_money")

    def test_unit_limit_is_per_player(self):
        a = arena(money=100000)
        fill_to_limit(a, 0)
        a.act(0, spawn("swordsman"))
        self.assertEqual(a.actions[-1]["reason"], "unit_limit")
        self.assertEqual(a.money[0], 100000)
        a.act(1, spawn("swordsman"))
        self.assertTrue(a.actions[-1]["valid"])

    def test_unit_limit_checked_before_cooldown(self):
        a = arena(money=100000)
        a.act(0, spawn("swordsman"))
        fill_to_limit(a, 0)
        a.act(0, spawn("swordsman"))
        self.assertEqual(a.actions[-1]["reason"], "unit_limit")


class TestUpgradeIncome(unittest.TestCase):
    def test_valid_upgrade(self):
        a = arena()
        a.act(1, UPGRADE)
        self.assertEqual(a.money[1], 1000 - rules.UPGRADE_INCOME_COST)
        self.assertEqual(a.income, [rules.START_INCOME, rules.START_INCOME + rules.UPGRADE_INCOME_STEP])
        ev = a.events[-1]
        self.assertEqual((ev["event"], ev["player"], ev["income"]), ("upgrade_income", 1, a.income[1]))
        self.assertEqual(validate_event(ev), [])
        self.assertTrue(a.actions[-1]["valid"])

    def test_insufficient_money(self):
        a = arena(money=rules.UPGRADE_INCOME_COST - 1)
        a.act(0, UPGRADE)
        self.assertEqual(a.actions[-1]["reason"], "insufficient_money")
        self.assertEqual(a.income[0], rules.START_INCOME)

    def test_income_cap(self):
        a = arena(money=100000)
        while a.income[0] < rules.INCOME_CAP:
            a.act(0, UPGRADE)
            self.assertTrue(a.actions[-1]["valid"])
        money = a.money[0]
        a.act(0, UPGRADE)
        self.assertEqual(a.actions[-1]["reason"], "income_cap")
        self.assertEqual((a.money[0], a.income[0]), (money, rules.INCOME_CAP))


class TestMalformed(unittest.TestCase):
    CASES = [
        ({"action": "fly"}, "unknown_action"),
        ({}, "unknown_action"),
        ("spawn", "unknown_action"),
        (None, "unknown_action"),
        ({"action": "spawn"}, "unknown_unit"),
        ({"action": "spawn", "unit": "dragon"}, "unknown_unit"),
    ]

    def test_reasons_and_wait_substitution(self):
        for action, reason in self.CASES:
            with self.subTest(action=action):
                a = arena()
                a.act(0, action)
                rec = a.actions[-1]
                self.assertEqual((rec["valid"], rec["reason"]), (False, reason))
                self.assertEqual(a.money[0], 1000)
                self.assertEqual(a.units, [])
                ev = a.events[-1]
                self.assertEqual((ev["event"], ev["reason"]), ("invalid_action", reason))
                self.assertEqual(validate_event(ev), [])
                if not isinstance(action, dict):
                    self.assertEqual(rec["action"], {"action": "wait"})

    def test_action_records_match_mock_rules(self):
        from battlecats_mock.engine import MockArena
        for action, _ in self.CASES + [({"action": "wait"}, "ok")]:
            with self.subTest(action=action):
                a, m = arena(), MockArena(rules.SCENARIOS["basic"])
                a.act(0, action)
                m.act(0, action)
                self.assertEqual(a.actions[-1], m.actions[-1])

    def test_wait_is_valid_and_logs_nothing(self):
        a = arena()
        a.act(0, {"action": "wait"})
        self.assertEqual(a.actions[-1], {"tick": 0, "player": 0, "action": {"action": "wait"},
                                         "valid": True, "reason": "ok"})
        self.assertEqual(a.events, [])


class TestIncome(unittest.TestCase):
    def test_income_added_every_income_every_ticks(self):
        a = arena(money=0)
        for t in range(1, 3 * rules.INCOME_EVERY + 1):
            a.start_tick()
            self.assertEqual(a.tick, t)
            self.assertEqual(a.money, [rules.START_INCOME * (t // rules.INCOME_EVERY)] * 2)

    def test_upgraded_income_is_added(self):
        a = arena(money=rules.UPGRADE_INCOME_COST)
        a.act(0, UPGRADE)
        for _ in range(rules.INCOME_EVERY):
            a.start_tick()
        self.assertEqual(a.money, [rules.START_INCOME + rules.UPGRADE_INCOME_STEP,
                                   rules.UPGRADE_INCOME_COST + rules.START_INCOME])

    def test_income_capped_at_money_cap(self):
        a = arena(money=rules.MONEY_CAP - 3)
        for _ in range(rules.INCOME_EVERY):
            a.start_tick()
        self.assertEqual(a.money, [rules.MONEY_CAP] * 2)

    def test_money_above_cap_is_unchanged(self):
        a = arena(money=rules.MONEY_CAP + 50)
        for _ in range(rules.INCOME_EVERY):
            a.start_tick()
        self.assertEqual(a.money, [rules.MONEY_CAP + 50] * 2)

    def test_start_tick_reduces_attack_wait_to_zero(self):
        a = arena()
        a.units.append(UnitState(id=1, owner=0, type="shield", position=10, hp=1, attack_wait=2))
        a.start_tick()
        self.assertEqual(a.units[0].attack_wait, 1)
        a.start_tick()
        a.start_tick()
        self.assertEqual(a.units[0].attack_wait, 0)


class TestProvenance(unittest.TestCase):
    def test_cause_on_spawn_upgrade_invalid(self):
        a = arena(provenance=True)
        a.act(0, spawn("archer"))       # 行動番号 0
        a.act(1, {"action": "wait"})    # 1
        a.act(0, spawn("archer"))       # 2 クールタイム中
        a.act(1, UPGRADE)               # 3
        uid = a.units[0].id
        self.assertEqual([(e["event"], e["cause"]) for e in a.events],
                         [("spawn", {"action_seq": 0, "unit_id": uid}),
                          ("invalid_action", {"action_seq": 2}),
                          ("upgrade_income", {"action_seq": 3})])
        self.assertEqual(a.units[0].origin, 0)
        for e in a.events:
            self.assertEqual(validate_event(e), [])

    def test_log_without_cause_gets_null_seq(self):
        a = arena(provenance=True)
        a.log("bot_error", player=0, error="x")
        self.assertEqual(a.events[-1]["cause"], {"action_seq": None})

    def test_no_cause_without_provenance(self):
        a = arena()
        a.act(0, spawn("archer"))
        a.act(0, spawn("archer"))
        a.act(0, None)
        self.assertTrue(all("cause" not in e for e in a.events))


if __name__ == "__main__":
    unittest.main()
