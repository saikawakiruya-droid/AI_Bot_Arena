"""サマリーの追加指標の集計のテスト(要件 2.9, 6.4, 6.5、設計 Metrics)。

MetricsRecorder に収入・召喚・収入アップ・攻撃・撃破・無効な行動を通知し、
extras(end_reason) の各項目と、契約のサマリー指標の検証を確かめる。
"""
import unittest

import helpers  # noqa: F401  sys.path の設定
from arena_interface.validate import END_REASONS, validate_summary_metrics  # noqa: E402
from battlecats_engine import rules  # noqa: E402
from battlecats_engine.metrics import MetricsRecorder  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
