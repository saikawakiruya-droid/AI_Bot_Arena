"""サマリーの追加指標・破壊率・勝敗と終わり方のテスト(要件 7.1〜7.5, 11.3〜11.5、設計 Metrics・Arena)。"""
import dataclasses
import unittest
from fractions import Fraction

import helpers  # sys.path の設定
from helpers import place_unit, skirmish

from arena_interface.validate import (END_REASONS, SUMMARY_PAIR_INTS, validate_event, validate_summary,  # noqa: E402
                                      validate_summary_metrics)
from clash_engine.arena import Arena  # noqa: E402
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


REQUIRED = ("schema_version", "game", "winner", "ticks", "seed", "destruction_pct", "money", "action_count",
            "invalid_actions", "invalid_action_rate", "damage_dealt")


def match_end(a):
    ends = [e for e in a.events if e["event"] == "match_end"]
    assert len(ends) == 1, ends
    return ends[0]


def siege(a, attacker):
    """attacker の兵士を相手のタウンホールの隣に置く。"""
    th = a.town_hall(1 - attacker)
    return place_unit(a, attacker, "soldier", th.x + (-1 if attacker == 0 else 1), th.y)


class TestOutcome(unittest.TestCase):
    def test_town_hall_destroyed_ends_and_other_wins(self):
        for loser in (0, 1):
            a = Arena("basic")
            a.town_hall(loser).hp = 5
            siege(a, 1 - loser)
            a.step()
            self.assertTrue(a.finished())
            self.assertEqual(a.tick, 1)
            self.assertEqual(a.winner(), 1 - loser)
            self.assertEqual(a.end_reason(), "base_destroyed")
            self.assertEqual(a.town_hall(loser).hp, 0)
            ev = [e for e in a.events if e["event"] == "destroyed"]
            self.assertEqual([(e["player"], e["building"], e["id"]) for e in ev],
                             [(1 - loser, "town_hall", a.town_hall(loser).id)])

    def test_both_town_halls_same_tick_is_draw(self):
        a = Arena("basic")
        for p in (0, 1):
            a.town_hall(p).hp = 5
            siege(a, p)
        a.step()
        self.assertTrue(a.finished())
        self.assertIsNone(a.winner())
        self.assertEqual(a.end_reason(), "base_destroyed")

    def test_max_ticks_higher_enemy_destruction_wins(self):
        for attacker in (0, 1):
            a = Arena(dataclasses.replace(rules.SCENARIOS["basic"], max_ticks=4))
            siege(a, attacker)
            while not a.finished():
                a.step()
            self.assertEqual(a.tick, 4)
            self.assertEqual(a.end_reason(), "max_ticks")
            self.assertEqual(a.winner(), attacker)
            summ = a.close("max_ticks")
            self.assertGreater(summ["destruction_pct"][1 - attacker], 0)
            self.assertEqual(summ["destruction_pct"][attacker], 0.0)

    def test_max_ticks_same_destruction_is_draw(self):
        a = Arena("short")
        while not a.finished():
            a.step()
        self.assertEqual((a.tick, a.end_reason(), a.winner()), (20, "max_ticks", None))

    def test_winner_compares_unrounded_ratios(self):
        a = Arena("basic")
        a.ledger.max_hp = [3000, 3000]
        a.ledger.lost_hp = [1, 1]
        self.assertIsNone(a.winner())
        a.ledger.lost_hp = [3, 2]     # 丸めるとどちらも 0.1%
        self.assertEqual(a.ledger.pct(), [0.1, 0.1])
        self.assertEqual(a.winner(), 1)
        a.ledger.lost_hp = [2, 3]
        self.assertEqual(a.winner(), 0)

    def test_stopped_uses_same_rule_at_that_moment(self):
        a = Arena("basic")
        siege(a, 1)
        for _ in range(3):
            a.step()
        summ = a.close("stopped", stopped_by=1)
        self.assertEqual(summ["winner"], 1)
        self.assertEqual(summ["end_reason"], "stopped")
        end = match_end(a)
        self.assertEqual((end["winner"], end["ticks"], end["end_reason"], end["stopped_by"]), (1, 3, "stopped", 1))
        self.assertEqual(end["destruction_pct"], summ["destruction_pct"])

    def test_aborted(self):
        a = Arena("basic")
        a.step()
        summ = a.close("aborted", aborted=True)
        self.assertEqual((summ["winner"], summ["end_reason"]), (None, "aborted"))
        end = match_end(a)
        self.assertIs(end["aborted"], True)
        self.assertNotIn("stopped_by", end)

    def test_match_end_records_destruction_and_end_reason(self):
        a = Arena("basic")
        a.town_hall(1).hp = 5
        siege(a, 0)
        a.step()
        summ = a.close(a.end_reason())
        end = match_end(a)
        self.assertEqual(end["tick"], 1)
        self.assertEqual((end["winner"], end["ticks"], end["end_reason"]), (0, 1, "base_destroyed"))
        self.assertEqual(end["destruction_pct"], summ["destruction_pct"])
        self.assertEqual(validate_event(end, "clash"), [])


class TestSummary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a = skirmish()
        a.act(0, {"action": "build", "building": "tower", "x": 99, "y": 0})       # 無効(範囲外)
        a.act(1, {"action": "train", "unit": "soldier"})                          # 無効(兵舎なし)
        for x, y in ((14, 9), (13, 10), (14, 10)):                                # 陣営1 の鉱山の脇に別働隊
            place_unit(a, 0, "soldier", x, y)
        while not a.finished():
            a.step()
        cls.a = a
        cls.summ = a.close(a.end_reason())

    def events(self, kind):
        return [e for e in self.a.events if e["event"] == kind]

    def test_passes_contract_with_required_and_extras(self):
        self.assertEqual(validate_summary(self.summ, "clash"), [])
        self.assertEqual(validate_summary_metrics(self.summ, "clash"), [])
        for k in REQUIRED + tuple(SUMMARY_PAIR_INTS) + ("resource_efficiency", "invalid_reasons", "unit_stats",
                                                        "end_reason"):
            self.assertIn(k, self.summ)
        self.assertEqual((self.summ["game"], self.summ["seed"], self.summ["ticks"]), ("clash", 1, self.a.tick))
        self.assertEqual(self.summ["money"], self.a.money)
        self.assertEqual(self.summ["destruction_pct"], self.a.ledger.pct())

    def test_actions_counted(self):
        self.assertEqual(self.summ["action_count"], len(self.a.actions))
        self.assertEqual(self.summ["invalid_actions"], 2)
        self.assertEqual(self.summ["invalid_action_rate"], round(2 / len(self.a.actions), 4))
        self.assertEqual(self.summ["invalid_reasons"], [{"out_of_bounds": 1}, {"no_barracks": 1}])

    def test_damage_matches_hit_events(self):
        hits = self.events("hit")
        self.assertTrue(hits)
        for p in (0, 1):
            mine = [e for e in hits if e["player"] == p]
            self.assertEqual(self.summ["damage_dealt"][p], sum(e["damage"] for e in mine))
            self.assertEqual(self.summ["base_damage_dealt"][p],
                             sum(e["damage"] for e in mine if e["target"] == "building"))
            self.assertEqual(self.summ["unit_damage_dealt"][p],
                             sum(e["damage"] for e in mine if e["target"] == "unit"))

    def test_kills_and_destroyed_match_events(self):
        deaths = self.events("death")
        self.assertTrue(deaths)
        self.assertTrue(self.events("destroyed"))
        for p in (0, 1):
            self.assertEqual(self.summ["units_lost"][p], sum(e["player"] == p for e in deaths))
            self.assertEqual(self.summ["kills"][p], sum(e["player"] != p for e in deaths))
            self.assertEqual(self.summ["buildings_destroyed"][p],
                             sum(e["player"] == p for e in self.events("destroyed")))
        self.assertEqual(self.summ["units_spawned"], [sum(e["player"] == p for e in self.events("deploy"))
                                                      for p in (0, 1)])

    def test_money_spent_matches_valid_actions(self):
        costs = {"tower": 100, "mine": 80, "wall": 15}
        self.assertEqual(self.summ["money_spent"], [sum(costs.values())] * 2)

    def test_all_events_pass_contract(self):
        for e in self.a.events:
            self.assertEqual(validate_event(e, "clash"), [], e)


if __name__ == "__main__":
    unittest.main()
