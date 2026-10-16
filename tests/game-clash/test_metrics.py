"""サマリーの追加指標と破壊率のテスト(要件 7.3, 7.4, 11.4, 11.5、設計 Metrics)。"""
import unittest
from fractions import Fraction

import helpers  # sys.path の設定

from arena_interface.validate import END_REASONS, SUMMARY_PAIR_INTS, validate_summary_metrics  # noqa: E402
from clash_engine import metrics, rules  # noqa: E402
from clash_engine.metrics import DestructionLedger, MetricsRecorder  # noqa: E402


def sample_recorder():
    """陣営0 がユニットで攻め、陣営1 が防衛塔で守る小さな試合の通知。"""
    m = MetricsRecorder()
    m.on_income(0, 10)
    m.on_income(1, 6)
    m.on_income(0, 4)
    m.on_spend(0, 120)   # 兵舎
    m.on_spend(0, 30)    # 訓練
    m.on_spend(0, 50)
    m.on_spend(1, 100)   # 防衛塔
    m.on_deploy(0, "soldier")
    m.on_deploy(0, "archer")
    # 陣営0 の兵士が陣営1 の防衛塔へ、弓兵がタウンホールへ
    m.on_hit(0, "soldier", "unit", 1, "building", "tower", 11)
    m.on_hit(0, "archer", "unit", 1, "building", "town_hall", 8)
    # 陣営1 の防衛塔が陣営0 の弓兵へ(撃破)
    m.on_hit(1, "tower", "building", 0, "unit", "archer", 13)
    m.on_hit(1, "tower", "building", 0, "unit", "archer", 32)
    m.on_death(0, "archer", 1, "tower", "building")
    # 陣営0 の兵士が陣営1 の兵士へ(撃破)
    m.on_deploy(1, "soldier")
    m.on_hit(0, "soldier", "unit", 1, "unit", "soldier", 9)
    m.on_death(1, "soldier", 0, "soldier", "unit")
    m.on_destroyed(1, "tower", 0)
    m.on_destroyed(1, "wall", 0)
    m.on_invalid(0, "insufficient_money")
    m.on_invalid(0, "insufficient_money")
    m.on_invalid(1, "no_barracks")
    return m


class TestMetricsRecorder(unittest.TestCase):
    def setUp(self):
        self.x = sample_recorder().extras("max_ticks")

    def test_damage_split_by_target_kind(self):
        self.assertEqual(self.x["base_damage_dealt"], [19, 0])
        self.assertEqual(self.x["unit_damage_dealt"], [9, 45])

    def test_money_earned_and_spent(self):
        self.assertEqual(self.x["money_earned"], [14, 6])
        self.assertEqual(self.x["money_spent"], [200, 100])

    def test_resource_efficiency(self):
        self.assertEqual(self.x["resource_efficiency"], [round(28 / 200, 4), round(45 / 100, 4)])

    def test_resource_efficiency_zero_spent_is_zero(self):
        m = MetricsRecorder()
        m.on_hit(1, "tower", "building", 0, "unit", "soldier", 12)
        self.assertEqual(m.extras("max_ticks")["resource_efficiency"], [0.0, 0.0])

    def test_counts(self):
        self.assertEqual(self.x["units_spawned"], [2, 1])
        self.assertEqual(self.x["units_lost"], [1, 1])
        self.assertEqual(self.x["kills"], [1, 1])            # 防衛塔の撃破も陣営の撃破数に入る
        self.assertEqual(self.x["buildings_destroyed"], [2, 0])

    def test_invalid_reasons(self):
        self.assertEqual(self.x["invalid_reasons"], [{"insufficient_money": 2}, {"no_barracks": 1}])
        self.assertEqual(MetricsRecorder().extras("max_ticks")["invalid_reasons"], [{}, {}])

    def test_unit_stats_all_kinds_without_tower_share(self):
        st = self.x["unit_stats"]
        for p in (0, 1):
            self.assertEqual(set(st[p]), set(rules.UNITS))
        self.assertEqual(st[0]["soldier"], {"spawned": 1, "lost": 0, "kills": 1, "damage_dealt": 20, "damage_taken": 0})
        # 防衛塔に受けたダメージは被ダメージに入る
        self.assertEqual(st[0]["archer"], {"spawned": 1, "lost": 1, "kills": 0, "damage_dealt": 8, "damage_taken": 45})
        # 防衛塔の与ダメージ・撃破はユニットの戦績に入れない
        self.assertEqual(st[1]["soldier"], {"spawned": 1, "lost": 1, "kills": 0, "damage_dealt": 0, "damage_taken": 9})
        self.assertEqual(st[1]["archer"], dict.fromkeys(("spawned", "lost", "kills", "damage_dealt", "damage_taken"), 0))
        self.assertNotIn("tower", st[1])

    def test_end_reason(self):
        for r in END_REASONS:
            self.assertEqual(MetricsRecorder().extras(r)["end_reason"], r)
        with self.assertRaises(ValueError) as cm:
            MetricsRecorder().extras("timeout")
        self.assertIn("max_ticks", str(cm.exception))

    def test_extras_pass_contract_validation(self):
        self.assertEqual(validate_summary_metrics(self.x, "clash"), [])
        self.assertEqual(validate_summary_metrics(MetricsRecorder().extras("aborted"), "clash"), [])
        for k in SUMMARY_PAIR_INTS:
            self.assertIn(k, self.x)

    def test_extras_returns_fresh_values(self):
        m = sample_recorder()
        a = m.extras("max_ticks")
        a["kills"][0] = 99
        a["unit_stats"][0]["soldier"]["kills"] = 99
        a["invalid_reasons"][0]["x"] = 1
        self.assertEqual(m.extras("max_ticks"), self.x)

    def test_total_damage(self):
        m = sample_recorder()
        self.assertEqual(m.damage_dealt(), [28, 45])


class TestDestructionLedger(unittest.TestCase):
    def test_empty_is_zero(self):
        d = DestructionLedger()
        self.assertEqual(d.ratio(0), Fraction(0))
        self.assertEqual(d.pct(), [0.0, 0.0])

    def test_ratio_is_lost_over_max_hp_excluding_walls(self):
        d = DestructionLedger()
        th = rules.BUILDINGS["town_hall"].levels[0].hp
        tw = rules.BUILDINGS["tower"].levels[0].hp
        d.on_built(1, "town_hall", th)
        d.on_built(1, "tower", tw)
        d.on_built(1, "wall", 150)
        d.on_damaged(1, "tower", 82)
        d.on_damaged(1, "wall", 150)            # 壁は数えない
        self.assertEqual(d.ratio(1), Fraction(82, th + tw))
        self.assertEqual(d.ratio(0), Fraction(0))
        self.assertEqual(d.pct(), [0.0, round(82 / (th + tw) * 100, 1)])

    def test_upgrade_increases_max_hp(self):
        d = DestructionLedger()
        d.on_built(0, "town_hall", 600)
        d.on_damaged(0, "town_hall", 300)
        self.assertEqual(d.ratio(0), Fraction(1, 2))
        d.on_upgraded(0, "town_hall", 200)
        self.assertEqual(d.ratio(0), Fraction(300, 800))
        d.on_upgraded(0, "wall", 100)
        self.assertEqual(d.ratio(0), Fraction(300, 800))

    def test_destroyed_buildings_still_count(self):
        d = DestructionLedger()
        d.on_built(0, "town_hall", 600)
        d.on_built(0, "mine", 120)
        d.on_damaged(0, "mine", 120)             # 壊れても最大HPの合計から外さない
        self.assertEqual(d.ratio(0), Fraction(120, 720))

    def test_ratios_compare_before_rounding(self):
        d = DestructionLedger()
        d.on_built(0, "town_hall", 1000)
        d.on_built(1, "town_hall", 1000)
        d.on_damaged(0, "town_hall", 333)
        d.on_damaged(1, "town_hall", 334)
        self.assertEqual(d.pct(), [33.3, 33.4])
        d2 = DestructionLedger()
        d2.on_built(0, "town_hall", 10000)
        d2.on_built(1, "town_hall", 10000)
        d2.on_damaged(0, "town_hall", 3331)
        d2.on_damaged(1, "town_hall", 3334)
        self.assertEqual(d2.pct()[0], d2.pct()[1])   # 丸めると同じ
        self.assertLess(d2.ratio(0), d2.ratio(1))    # 丸める前は違う

    def test_pct_is_in_range(self):
        d = DestructionLedger()
        d.on_built(0, "mine", 120)
        d.on_damaged(0, "mine", 120)
        self.assertEqual(d.pct(), [100.0, 0.0])
        self.assertEqual(d.ratio(0), Fraction(1))


class TestModule(unittest.TestCase):
    def test_end_reasons_match_contract(self):
        self.assertEqual(metrics.END_REASONS, END_REASONS)


if __name__ == "__main__":
    unittest.main()
