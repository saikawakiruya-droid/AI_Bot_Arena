"""経済のテスト(要件 3.3, 3.6, 4.1, 4.2, 4.4、設計 Economy)。

収入=基本+鉱山のレベルごとの生産量、資金の上限、訓練の列(先入れ先出し・並行数=兵舎のレベルの合計・
兵舎が無いと止まり再建で再開)、タウンホールのレベルによる上限。
"""
import unittest

import helpers  # sys.path の設定
from helpers import building

from clash_engine import economy, rules  # noqa: E402


class TestIncome(unittest.TestCase):
    def test_base_income_without_mines(self):
        self.assertEqual(economy.income_of([building(1, 0, "town_hall", 1, 6)]), rules.START_INCOME)
        self.assertEqual(economy.income_of([]), rules.START_INCOME)

    def test_income_adds_mine_output_by_level(self):
        bs = [building(1, 0, "town_hall", 1, 6), building(2, 0, "mine", 2, 2, level=1),
              building(3, 0, "mine", 2, 3, level=3), building(4, 0, "tower", 2, 4),
              building(5, 0, "barracks", 2, 5, level=2)]
        lv = rules.BUILDINGS["mine"].levels
        self.assertEqual(economy.income_of(bs), rules.START_INCOME + lv[0].income + lv[2].income)
        self.assertEqual(economy.income_of(bs), 6 + 4 + 8)

    def test_income_ignores_destroyed_mines(self):
        bs = [building(2, 0, "mine", 2, 2, hp=0)]
        self.assertEqual(economy.income_of(bs), rules.START_INCOME)


class TestMoneyCap(unittest.TestCase):
    def test_cap_by_town_hall_level(self):
        for lv in (1, 2, 3):
            self.assertEqual(economy.money_cap_of(lv), rules.TOWN_HALL_LEVELS[lv - 1].money_cap)
        self.assertEqual([economy.money_cap_of(lv) for lv in (1, 2, 3)], [800, 1200, 1600])

    def test_income_below_cap_is_added(self):
        self.assertEqual(economy.apply_income(300, 10, 1), 310)

    def test_income_stops_at_cap(self):
        self.assertEqual(economy.apply_income(795, 10, 1), 800)
        self.assertEqual(economy.apply_income(1195, 10, 2), 1200)

    def test_money_at_or_above_cap_is_unchanged(self):
        self.assertEqual(economy.apply_income(800, 10, 1), 800)
        self.assertEqual(economy.apply_income(900, 10, 1), 900)   # 上限を下げても減らさない

    def test_higher_town_hall_level_raises_cap(self):
        self.assertEqual(economy.apply_income(800, 10, 2), 810)


class TestTownHallLimits(unittest.TestCase):
    def test_army_cap_changes_with_level(self):
        self.assertEqual([economy.army_cap_of(lv) for lv in (1, 2, 3)], [10, 16, 22])
        for lv in (1, 2, 3):
            self.assertEqual(economy.army_cap_of(lv), rules.TOWN_HALL_LEVELS[lv - 1].army_cap)

    def test_building_limit_changes_with_level(self):
        expected = {"tower": (2, 3, 4), "mine": (2, 3, 4), "wall": (12, 20, 28), "barracks": (1, 2, 2)}
        for kind, values in expected.items():
            self.assertEqual(tuple(economy.building_limit_of(lv, kind) for lv in (1, 2, 3)), values, kind)
            for lv in (1, 2, 3):
                self.assertEqual(economy.building_limit_of(lv, kind), rules.TOWN_HALL_LEVELS[lv - 1].limits[kind])


class TestTrainingSlots(unittest.TestCase):
    def test_slots_sum_barracks_levels(self):
        bs = [building(1, 0, "town_hall", 1, 6), building(2, 0, "barracks", 2, 2, level=1),
              building(3, 0, "barracks", 2, 3, level=3), building(4, 0, "mine", 2, 4, level=3)]
        self.assertEqual(economy.training_slots_of(bs), 1 + 3)

    def test_no_barracks_means_zero_slots(self):
        self.assertEqual(economy.training_slots_of([building(1, 0, "town_hall", 1, 6)]), 0)
        self.assertEqual(economy.training_slots_of([building(2, 0, "barracks", 2, 2, hp=0)]), 0)


class TestTrainingQueue(unittest.TestCase):
    def test_push_sets_train_time_and_keeps_order(self):
        q = economy.TrainingQueue()
        q.push("archer", 3)
        q.push("soldier", None)
        self.assertEqual([(e.unit, e.remaining, e.origin) for e in q.entries],
                         [("archer", rules.UNITS["archer"].train_time, 3),
                          ("soldier", rules.UNITS["soldier"].train_time, None)])

    def test_completes_after_train_time_with_one_slot(self):
        q = economy.TrainingQueue()
        q.push("soldier", 1)
        t = rules.UNITS["soldier"].train_time
        for _ in range(t - 1):
            self.assertEqual(q.advance(1), [])
        done = q.advance(1)
        self.assertEqual([(e.unit, e.origin) for e in done], [("soldier", 1)])
        self.assertEqual(q.entries, [])

    def test_fifo_only_head_entries_progress(self):
        q = economy.TrainingQueue()
        q.push("soldier", 1)
        q.push("soldier", 2)
        q.advance(1)
        self.assertEqual([e.remaining for e in q.entries], [3, 4])
        done = []
        for _ in range(3):
            done += q.advance(1)
        self.assertEqual([e.origin for e in done], [1])
        self.assertEqual([e.remaining for e in q.entries], [4])

    def test_parallel_slots_progress_multiple_heads(self):
        q = economy.TrainingQueue()
        for i, u in enumerate(("soldier", "archer", "soldier")):
            q.push(u, i)
        q.advance(2)
        self.assertEqual([e.remaining for e in q.entries], [3, 5, 4])
        done = []
        for _ in range(3):
            done += q.advance(2)
        self.assertEqual([e.origin for e in done], [0])
        # 3件目は先頭の2件に入るまで進まない
        self.assertEqual([(e.unit, e.remaining) for e in q.entries], [("archer", 2), ("soldier", 4)])
        q.advance(2)                             # 先頭が抜けたので次の2件(archer, soldier)が進む
        self.assertEqual([(e.unit, e.remaining) for e in q.entries], [("archer", 1), ("soldier", 3)])

    def test_completed_entries_keep_queue_order(self):
        q = economy.TrainingQueue()
        q.push("archer", 0)
        q.push("soldier", 1)
        q.push("soldier", 2)
        done = []
        for _ in range(6):
            done += q.advance(3)
        self.assertEqual([e.origin for e in done], [1, 2, 0])
        # 同じ tick に完了したものは列の順
        q2 = economy.TrainingQueue()
        q2.push("soldier", 5)
        q2.push("soldier", 6)
        out = []
        for _ in range(4):
            out = q2.advance(2) or out
        self.assertEqual([e.origin for e in out], [5, 6])

    def test_zero_slots_does_not_progress_and_keeps_progress(self):
        q = economy.TrainingQueue()
        q.push("soldier", 1)
        q.advance(1)
        q.advance(1)
        for _ in range(10):
            self.assertEqual(q.advance(0), [])   # 兵舎が無い間は進まない
        self.assertEqual(q.entries[0].remaining, 2)
        q.advance(1)                             # 再建で再開(進み具合を保つ)
        self.assertEqual([e.origin for e in q.advance(1)], [1])

    def test_counts_by_unit_type(self):
        q = economy.TrainingQueue()
        self.assertEqual(q.counts(), {"soldier": 0, "archer": 0})
        q.push("archer", None)
        q.push("archer", None)
        q.push("soldier", None)
        self.assertEqual(q.counts(), {"soldier": 1, "archer": 2})
        self.assertEqual(len(q), 3)


if __name__ == "__main__":
    unittest.main()
