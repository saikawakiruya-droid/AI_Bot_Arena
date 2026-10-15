"""サマリーの追加指標の集計のテスト(要件 2.9, 6.4, 6.5、設計 Metrics)。

MetricsRecorder に収入・召喚・収入アップ・攻撃・撃破・無効な行動を通知し、
extras(end_reason) の各項目と、契約のサマリー指標の検証を確かめる。
"""
import unittest

import helpers  # noqa: F401  sys.path の設定
from arena_interface.validate import END_REASONS, validate_summary_metrics  # noqa: E402
from battlecats_engine import rules  # noqa: E402
from battlecats_engine.metrics import MetricsRecorder  # noqa: E402
from battlecats_engine.arena import Arena  # noqa: E402
from battlecats_engine.combat import UnitState  # noqa: E402
from arena_interface.validate import validate_summary  # noqa: E402
import dataclasses  # noqa: E402

KINDS = tuple(rules.UNITS)


def sample():
    """陣営0が攻め、陣営1が少し反撃する手回しの記録。"""
    m = MetricsRecorder()
    m.on_income(0, 10)
    m.on_income(1, 10)
    m.on_income(0, 7)                       # 上限で一部だけ増えた
    m.on_spawn(0, "swordsman", 50)
    m.on_spawn(0, "archer", 80)
    m.on_spawn(1, "shield", 100)
    m.on_upgrade(0, 200)
    m.on_hit(0, "swordsman", "shield", 12)  # ユニットへ
    m.on_hit(0, "archer", "shield", 9)
    m.on_hit(1, "shield", "swordsman", 5)
    m.on_hit(0, "archer", None, 30)         # 基地へ
    m.on_death(1, "shield", 0, "archer")    # 陣営1の shield を陣営0の archer が倒す
    m.on_invalid(1, "insufficient_money")
    m.on_invalid(1, "insufficient_money")
    m.on_invalid(0, "spawn_cooldown")
    return m


class TestExtras(unittest.TestCase):
    def setUp(self):
        self.x = sample().extras("base_destroyed")

    def test_damage_split_between_base_and_units(self):
        self.assertEqual(self.x["unit_damage_dealt"], [21, 5])
        self.assertEqual(self.x["base_damage_dealt"], [30, 0])

    def test_money_earned_and_spent(self):
        self.assertEqual(self.x["money_earned"], [17, 10])
        self.assertEqual(self.x["money_spent"], [330, 100])

    def test_resource_efficiency(self):
        self.assertEqual(self.x["resource_efficiency"], [round(51 / 330, 4), 0.05])
        self.assertIsInstance(self.x["resource_efficiency"][0], float)

    def test_resource_efficiency_zero_when_nothing_spent(self):
        m = MetricsRecorder()
        m.on_hit(0, "swordsman", None, 10)
        x = m.extras("max_ticks")
        self.assertEqual(x["resource_efficiency"], [0.0, 0.0])
        self.assertIsInstance(x["resource_efficiency"][0], float)

    def test_counts(self):
        self.assertEqual(self.x["units_spawned"], [2, 1])
        self.assertEqual(self.x["units_lost"], [0, 1])
        self.assertEqual(self.x["kills"], [1, 0])

    def test_invalid_reasons_only_nonzero(self):
        self.assertEqual(self.x["invalid_reasons"],
                         [{"spawn_cooldown": 1}, {"insufficient_money": 2}])

    def test_unit_stats_has_all_kinds(self):
        for p in (0, 1):
            self.assertEqual(set(self.x["unit_stats"][p]), set(KINDS))
        s0, s1 = self.x["unit_stats"]
        self.assertEqual(s0["swordsman"], {"spawned": 1, "lost": 0, "kills": 0,
                                           "damage_dealt": 12, "damage_taken": 5})
        self.assertEqual(s0["archer"], {"spawned": 1, "lost": 0, "kills": 1,
                                        "damage_dealt": 39, "damage_taken": 0})
        self.assertEqual(s1["shield"], {"spawned": 1, "lost": 1, "kills": 0,
                                        "damage_dealt": 5, "damage_taken": 21})
        self.assertEqual(s0["shield"], dict.fromkeys(s0["shield"], 0))

    def test_end_reason(self):
        for r in END_REASONS:
            self.assertEqual(sample().extras(r)["end_reason"], r)

    def test_unknown_end_reason_rejected(self):
        with self.assertRaises(ValueError):
            sample().extras("timeout")

    def test_passes_contract_validation(self):
        for r in END_REASONS:
            self.assertEqual(validate_summary_metrics(sample().extras(r)), [])
        self.assertEqual(validate_summary_metrics(MetricsRecorder().extras("max_ticks")), [])

    def test_extras_is_a_fresh_copy(self):
        m = sample()
        x = m.extras("max_ticks")
        x["unit_stats"][0]["swordsman"]["spawned"] = 99
        x["invalid_reasons"][1]["insufficient_money"] = 99
        y = m.extras("max_ticks")
        self.assertEqual(y["unit_stats"][0]["swordsman"]["spawned"], 1)
        self.assertEqual(y["invalid_reasons"][1]["insufficient_money"], 2)



def spawner(kinds):
    """資金の許す限り kinds を順に召喚しようとする方針(クールタイム中・資金不足も出す)。"""
    state = {"i": 0}

    def policy(obs):
        k = kinds[state["i"] % len(kinds)]
        state["i"] += 1
        return {"action": "spawn", "unit": k}
    return policy


def wait(obs):
    return {"action": "wait"}


def make(**kw):
    return Arena(dataclasses.replace(rules.SCENARIOS["basic"], **kw))


class TestArenaSummary(unittest.TestCase):
    """Arena のサマリー: 勝敗・終わり方・イベントとの一致・契約の検証(要件 2.6〜2.9, 6.3〜6.5)。"""

    def full(self, seed=1):
        a = make(seed=seed, max_ticks=600, base_hp=400, start_money=300)
        summ = helpers.run_arena(a, [spawner(["swordsman", "archer", "shield"]), spawner(["shield", "swordsman"])])
        return a, summ

    def test_summary_passes_contract_with_metrics(self):
        a, summ = self.full()
        self.assertEqual(validate_summary(summ), [])
        self.assertEqual(validate_summary_metrics(summ), [])
        for k in ("schema_version", "game", "winner", "ticks", "seed", "base_hp", "money", "action_count",
                  "invalid_actions", "invalid_action_rate", "damage_dealt", "end_reason", "unit_stats"):
            self.assertIn(k, summ)
        self.assertEqual(summ["ticks"], a.tick)
        self.assertEqual(summ["action_count"], len(a.actions))
        self.assertEqual(summ["invalid_actions"], sum(not x["valid"] for x in a.actions))

    def test_totals_match_events(self):
        for seed in (1, 2, 3):
            a, summ = self.full(seed)
            ev = a.events
            for p in (0, 1):
                base = sum(e["damage"] for e in ev if e["event"] == "base_hit" and e["player"] == p)
                unit = sum(e["damage"] for e in ev if e["event"] == "hit" and e["player"] == p)
                self.assertEqual(summ["base_damage_dealt"][p], base)
                self.assertEqual(summ["unit_damage_dealt"][p], unit)
                self.assertEqual(summ["damage_dealt"][p], base + unit)
                self.assertEqual(summ["units_lost"][p], sum(e["event"] == "death" and e["player"] == p for e in ev))
                self.assertEqual(summ["units_spawned"][p], sum(e["event"] == "spawn" and e["player"] == p for e in ev))
                self.assertEqual(summ["kills"][p], sum(e["event"] == "death" and e["player"] != p for e in ev))
                reasons = {}
                for e in ev:
                    if e["event"] == "invalid_action" and e["player"] == p:
                        reasons[e["reason"]] = reasons.get(e["reason"], 0) + 1
                self.assertEqual(summ["invalid_reasons"][p], reasons)
                spent = sum(rules.UNITS[e["unit"]].cost for e in ev if e["event"] == "spawn" and e["player"] == p)
                self.assertEqual(summ["money_spent"][p], spent)
            self.assertTrue(any(e["event"] == "death" for e in ev), seed)

    def test_base_destroyed_other_side_wins(self):
        a, summ = self.full()
        self.assertEqual(summ["end_reason"], "base_destroyed")
        loser = 0 if a.base_hp[0] <= 0 else 1
        self.assertEqual(summ["winner"], 1 - loser)
        self.assertEqual(min(summ["base_hp"]), 0)
        end = a.events[-1]
        self.assertEqual((end["event"], end["winner"], end["ticks"], end["end_reason"]),
                         ("match_end", summ["winner"], a.tick, "base_destroyed"))

    def test_both_bases_fall_same_tick_is_draw(self):
        a = make(base_hp=1)
        a.units += [UnitState(id=1, owner=0, type="swordsman", position=rules.LANE_LENGTH - 1, hp=100),
                    UnitState(id=2, owner=1, type="swordsman", position=1, hp=100)]
        a.next_id = 3
        a.step()
        self.assertTrue(a.finished())
        self.assertEqual(a.end_reason(), "base_destroyed")
        summ = a.close(a.end_reason())
        self.assertEqual((summ["winner"], summ["base_hp"], summ["end_reason"]), (None, [0, 0], "base_destroyed"))

    def test_max_ticks_higher_base_hp_wins_or_draw(self):
        a = make(max_ticks=3)
        a.base_hp[1] -= 5
        summ = helpers.run_arena(a, [wait, wait])
        self.assertEqual((summ["winner"], summ["ticks"], summ["end_reason"]), (0, 3, "max_ticks"))
        b = make(max_ticks=3)
        summ = helpers.run_arena(b, [wait, wait])
        self.assertEqual((summ["winner"], summ["end_reason"]), (None, "max_ticks"))

    def test_close_records_extra_and_end_reason(self):
        a = make()
        summ = a.close("stopped", stopped_by=1)
        self.assertEqual(summ["end_reason"], "stopped")
        self.assertEqual((a.events[-1]["stopped_by"], a.events[-1]["end_reason"]), (1, "stopped"))
        self.assertEqual(a.events[-1]["base_hp"], [1000, 1000])

    def test_money_earned_matches_income(self):
        a = make(max_ticks=50, start_money=0)
        summ = helpers.run_arena(a, [wait, wait])
        self.assertEqual(summ["money_earned"], [10 * rules.START_INCOME] * 2)
        self.assertEqual(summ["money"], [10 * rules.START_INCOME] * 2)
        self.assertEqual(summ["resource_efficiency"], [0.0, 0.0])

if __name__ == "__main__":
    unittest.main()
