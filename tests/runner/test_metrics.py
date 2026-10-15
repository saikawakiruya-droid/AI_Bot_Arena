import math
import unittest

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.metrics import BotMetrics, PairedDiff, paired_diff, summarize, wilson
from arena_runner.types import BotRef, MatchRecord, MatchSpec, SeatStats

A = BotRef("script", "a", 1)
B = BotRef("script", "a", 2)
IDLE = BotRef("builtin", "idle", 1)
RUSH = BotRef("builtin", "rush", 1)


def rec(index, seats, winner, *, scenario="basic", seed=1, split="free", stats=None, engine_error=None,
        challenger_seat=0, fp="fp1"):
    """手で作る試合の記録(エンジンを動かさない)。"""
    if stats is None:
        stats = (SeatStats(), SeatStats())
    opp = seats[1 - challenger_seat]
    spec = MatchSpec(index, "battlecats", scenario, seed, seats, split,
                     f"{opp}|{scenario}|{seed}|{challenger_seat}")
    return MatchRecord(spec, winner, 100, stats, fp, None, engine_error)


def st(actions=0, invalid=0, spent=0, dealt=0, taken=0, anomalies=0):
    return SeatStats(actions, invalid, spent, dealt, taken, anomalies,
                     {"timeout": anomalies} if anomalies else {})


class WilsonTests(unittest.TestCase):
    def assertPair(self, got, expect, places=4):
        self.assertAlmostEqual(got[0], expect[0], places=places)
        self.assertAlmostEqual(got[1], expect[1], places=places)

    def test_known_values(self):
        self.assertPair(wilson(0, 10), (0.0, 0.2775))
        self.assertPair(wilson(5, 10), (0.2366, 0.7634))
        self.assertPair(wilson(10, 10), (0.7225, 1.0))

    def test_bounds_and_zero_games(self):
        self.assertEqual(wilson(0, 0), (0.0, 1.0))
        for s in range(0, 11):
            lo, hi = wilson(s, 10)
            self.assertGreaterEqual(lo, 0.0)
            self.assertLessEqual(hi, 1.0)
            self.assertLessEqual(lo, s / 10 + 1e-12)
            self.assertGreaterEqual(hi, s / 10 - 1e-12)

    def test_fractional_successes(self):
        lo, hi = wilson(2.5, 5)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)
        self.assertAlmostEqual((lo + hi) / 2, 0.5)


class SummarizeTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            # A は陣営0: 勝ち
            rec(0, (A, IDLE), 0, stats=(st(10, 1, 100, 30, 5, 1), st(10, 0, 0, 5, 30))),
            # A は陣営1: 負け
            rec(1, (IDLE, A), 0, stats=(st(10, 0, 0, 7, 20), st(10, 2, 50, 20, 7, 0)), challenger_seat=1),
            # A は陣営0: 引き分け、シナリオ decisive、相手 rush
            rec(2, (A, RUSH), None, scenario="decisive",
                stats=(st(20, 1, 150, 10, 10, 2), st(20, 0, 300, 10, 10))),
            # エンジンの異常: 除外
            rec(3, (A, RUSH), 0, stats=(st(99, 99, 99, 99, 99, 9), st()), engine_error="replay invalid"),
            # A が出ない試合
            rec(4, (IDLE, RUSH), 1),
        ]

    def test_overall(self):
        m = summarize(self.records, A)["all"]
        self.assertIsInstance(m, BotMetrics)
        self.assertEqual((m.games, m.wins, m.losses, m.draws), (3, 1, 1, 1))
        self.assertAlmostEqual(m.win_rate, 1 / 3)
        self.assertAlmostEqual(m.score_rate, 0.5)
        self.assertEqual(m.win_rate_ci, wilson(1, 3))
        self.assertEqual(m.score_rate_ci, wilson(1.5, 3))
        self.assertAlmostEqual(m.avg_damage_dealt, (30 + 20 + 10) / 3)
        self.assertAlmostEqual(m.avg_damage_taken, (5 + 7 + 10) / 3)
        self.assertAlmostEqual(m.resource_efficiency, 60 / 300)
        self.assertAlmostEqual(m.invalid_action_rate, 4 / 40)
        self.assertAlmostEqual(m.anomaly_rate, 3 / 40)

    def test_resource_efficiency_none_without_spending(self):
        records = [rec(0, (A, IDLE), 0, stats=(st(5, 0, 0, 40, 0), st()))]
        self.assertIsNone(summarize(records, A)["all"].resource_efficiency)

    def test_no_actions_gives_zero_rates(self):
        m = summarize([rec(0, (A, IDLE), None)], A)["all"]
        self.assertEqual((m.invalid_action_rate, m.anomaly_rate), (0.0, 0.0))

    def test_no_games(self):
        m = summarize([], A)["all"]
        self.assertEqual(m.games, 0)
        self.assertEqual((m.win_rate, m.score_rate), (0.0, 0.0))
        self.assertEqual(m.win_rate_ci, (0.0, 1.0))
        self.assertIsNone(m.resource_efficiency)
        self.assertEqual(summarize([], A, by="opponent"), {})

    def test_by_opponent(self):
        g = summarize(self.records, A, by="opponent")
        self.assertEqual(set(g), {str(IDLE), str(RUSH)})
        self.assertEqual((g[str(IDLE)].games, g[str(IDLE)].wins, g[str(IDLE)].losses), (2, 1, 1))
        self.assertEqual((g[str(RUSH)].games, g[str(RUSH)].draws), (1, 1))

    def test_by_scenario(self):
        g = summarize(self.records, A, by="scenario")
        self.assertEqual(set(g), {"basic", "decisive"})
        self.assertEqual(g["basic"].games, 2)
        self.assertEqual(g["decisive"].games, 1)

    def test_by_seat(self):
        g = summarize(self.records, A, by="seat")
        self.assertEqual(set(g), {"0", "1"})
        self.assertEqual((g["0"].games, g["0"].wins, g["0"].draws), (2, 1, 1))
        self.assertEqual((g["1"].games, g["1"].losses), (1, 1))
        self.assertAlmostEqual(g["1"].invalid_action_rate, 0.2)

    def test_engine_errors_excluded(self):
        only_err = [r for r in self.records if r.engine_error]
        self.assertEqual(summarize(only_err, A)["all"].games, 0)

    def test_unknown_by(self):
        with self.assertRaises(ValueError):
            summarize(self.records, A, by="color")


class PairedDiffTests(unittest.TestCase):
    def _pair(self, i, opp, seed, seat, before_score, after_score, split="holdout", scenario="basic"):
        """before と after を同じ条件(相手・シナリオ・シード・陣営)で1試合ずつ。得点は 1/0.5/0。"""
        def winner(score):
            if score == 0.5:
                return None
            return seat if score == 1 else 1 - seat
        out = []
        for k, (ref, score) in enumerate(((A, before_score), (B, after_score))):
            seats = (ref, opp) if seat == 0 else (opp, ref)
            out.append(rec(i * 2 + k, seats, winner(score), scenario=scenario, seed=seed, split=split,
                           challenger_seat=seat))
        return out

    def test_mean_and_ci(self):
        records = []
        records += self._pair(0, IDLE, 1, 0, 0, 1)      # +1
        records += self._pair(1, IDLE, 1, 1, 0.5, 1)    # +0.5
        records += self._pair(2, RUSH, 2, 0, 0, 0.5)    # +0.5
        records += self._pair(3, RUSH, 2, 1, 1, 1)      # 0
        d = paired_diff(records, A, B, "holdout")
        self.assertIsInstance(d, PairedDiff)
        self.assertEqual(d.pairs, 4)
        diffs = [1, 0.5, 0.5, 0]
        mean = sum(diffs) / 4
        sd = math.sqrt(sum((x - mean) ** 2 for x in diffs) / 3)
        self.assertAlmostEqual(d.mean, mean)
        self.assertAlmostEqual(d.ci[0], mean - 1.96 * sd / 2)
        self.assertAlmostEqual(d.ci[1], mean + 1.96 * sd / 2)

    def test_split_filter_and_engine_errors(self):
        records = self._pair(0, IDLE, 1, 0, 0, 1, split="dev") + self._pair(1, IDLE, 2, 0, 1, 0)
        broken = self._pair(2, IDLE, 3, 0, 0, 1)
        broken[1] = MatchRecord(broken[1].spec, broken[1].winner, 1, broken[1].seats, "fp1", None, "bad")
        records += broken
        dev = paired_diff(records, A, B, "dev")
        self.assertEqual((dev.pairs, dev.mean, dev.ci), (1, 1.0, None))
        hold = paired_diff(records, A, B, "holdout")
        self.assertEqual((hold.pairs, hold.mean, hold.ci), (1, -1.0, None))

    def test_unmatched_records_are_not_pairs(self):
        records = self._pair(0, IDLE, 1, 0, 0, 1)[:1] + self._pair(1, IDLE, 2, 0, 0, 1)[1:]
        d = paired_diff(records, A, B, "holdout")
        self.assertEqual((d.pairs, d.mean, d.ci), (0, 0.0, None))

    def test_zero_variance(self):
        records = self._pair(0, IDLE, 1, 0, 0, 1) + self._pair(1, IDLE, 2, 0, 0, 1)
        d = paired_diff(records, A, B, "holdout")
        self.assertEqual(d.ci, (1.0, 1.0))

    def test_custom_z(self):
        records = self._pair(0, IDLE, 1, 0, 0, 1) + self._pair(1, IDLE, 2, 0, 0, 0)
        narrow = paired_diff(records, A, B, "holdout", z=1.0)
        wide = paired_diff(records, A, B, "holdout")
        self.assertLess(narrow.ci[1] - narrow.ci[0], wide.ci[1] - wide.ci[0])


if __name__ == "__main__":
    unittest.main()
