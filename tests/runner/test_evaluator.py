import dataclasses
import random
import unittest

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.evaluator import Decision, DecisionRule, Evaluator
from arena_runner.metrics import paired_diff, summarize
from arena_runner.types import BotRef, MatchRecord, MatchSpec, SeatStats

BEFORE = BotRef("script", "me", 1)
AFTER = BotRef("script", "me", 2)
OPPS = (BotRef("builtin", "idle", 1), BotRef("builtin", "rush", 1))


def stats(actions=100, invalid=0, anomalies=0):
    return SeatStats(actions, invalid, 50, 10, 10, anomalies, {"timeout": anomalies} if anomalies else {})


def make_records(split, n_pairs, before_scores, after_scores, *, start=0, before_stats=None, after_stats=None,
                 fp="fp-basic", scenario="basic"):
    """n_pairs 組の対(同じ条件で before と after が1試合ずつ)を作る。得点の列は循環して使う。"""
    before_stats = before_stats or stats()
    after_stats = after_stats or stats()
    out = []
    for i in range(n_pairs):
        opp = OPPS[i % 2]
        seat = (i // 2) % 2
        seed = 1000 * (split == "holdout") + i
        key = f"{opp}|{scenario}|{seed}|{seat}"
        for ref, scores, s in ((BEFORE, before_scores, before_stats), (AFTER, after_scores, after_stats)):
            score = scores[i % len(scores)]
            winner = None if score == 0.5 else (seat if score == 1 else 1 - seat)
            seats = (ref, opp) if seat == 0 else (opp, ref)
            seat_stats = (s, stats()) if seat == 0 else (stats(), s)
            spec = MatchSpec(start + len(out), "battlecats", scenario, seed, seats, split, key)
            out.append(MatchRecord(spec, winner, 100, seat_stats, fp, None, None))
    return out


def improved(split, n=20, **kw):
    return make_records(split, n, [0, 0.5, 0], [1, 1, 0.5], **kw)


def unchanged(split, n=20, **kw):
    return make_records(split, n, [0, 1, 0.5, 1], [1, 0, 0.5, 1], **kw)


class AdoptTests(unittest.TestCase):
    def test_adopt_when_holdout_improves_and_rates_ok(self):
        records = improved("dev") + improved("holdout", start=100)
        d = Evaluator().decide(records, BEFORE, AFTER, truncated=False)
        self.assertIsInstance(d, Decision)
        self.assertEqual(d.verdict, "adopt")
        self.assertGreater(d.holdout.ci[0], 0)
        self.assertEqual(d.holdout.pairs, 20)
        self.assertEqual(d.dev.pairs, 20)
        self.assertEqual(d.rule, DecisionRule())
        self.assertTrue(d.reasons_ja)
        self.assertTrue(all(isinstance(r, str) for r in d.reasons_ja))
        self.assertEqual(d.before_metrics, summarize(records, BEFORE)["all"])
        self.assertEqual(d.after_metrics, summarize(records, AFTER)["all"])
        self.assertEqual(d.holdout, paired_diff(records, BEFORE, AFTER, "holdout"))

    def test_rates_count_only_challenger_seats(self):
        """修正前・修正後が相手として出た試合(条件の組の相手に含まれる場合)は、率の判定に数えない。"""
        records = improved("dev") + improved("holdout", start=100)
        # 修正前が挑戦者、修正後が相手の陣営に入った試合。相手側の修正後は異常だらけ
        spec = MatchSpec(500, "battlecats", "basic", 77, (BEFORE, AFTER), "dev", f"{AFTER}|basic|77|0")
        records.append(MatchRecord(spec, 0, 100, (stats(), stats(actions=100, anomalies=300)), "fp-basic", None, None))
        # 修正後が挑戦者、修正前が相手の陣営に入った試合。相手側の修正前は無効な行動だらけ
        spec = MatchSpec(501, "battlecats", "basic", 78, (AFTER, BEFORE), "dev", f"{BEFORE}|basic|78|0")
        records.append(MatchRecord(spec, 0, 100, (stats(), stats(invalid=100)), "fp-basic", None, None))
        d = Evaluator().decide(records, BEFORE, AFTER, truncated=False)
        self.assertEqual(d.verdict, "adopt", d.reasons_ja)
        self.assertEqual(d.after_metrics.anomaly_rate, 0.0)
        self.assertEqual(d.before_metrics.invalid_action_rate, 0.0)
        self.assertEqual(d.after_metrics.games, 41)   # 挑戦者として出た試合だけ(相手として出た1試合を除く)

    def test_defaults(self):
        r = DecisionRule()
        self.assertEqual((r.min_holdout_pairs, r.max_invalid_rate_increase, r.max_anomaly_rate, r.z),
                         (20, 0.01, 0.05, 1.96))

    def test_invalid_rate_increase_at_tolerance_is_ok(self):
        records = improved("holdout", before_stats=stats(100, 2), after_stats=stats(100, 3))
        self.assertEqual(Evaluator().decide(records, BEFORE, AFTER, False).verdict, "adopt")


class RejectTests(unittest.TestCase):
    def test_all_failed_conditions_are_listed(self):
        records = unchanged("holdout", before_stats=stats(100, 0), after_stats=stats(100, 10, anomalies=20))
        d = Evaluator().decide(records, BEFORE, AFTER, False)
        self.assertEqual(d.verdict, "reject")
        text = "\n".join(d.reasons_ja)
        self.assertIn("未使用条件", text)
        self.assertIn("無効行動率", text)
        self.assertIn("異常の率", text)
        self.assertEqual(len(d.reasons_ja), 3)
        self.assertNotIn("過学習の疑い", text)

    def test_only_rate_failure(self):
        records = improved("holdout", after_stats=stats(100, 5))
        d = Evaluator().decide(records, BEFORE, AFTER, False)
        self.assertEqual(d.verdict, "reject")
        self.assertEqual(len(d.reasons_ja), 1)
        self.assertIn("無効行動率", d.reasons_ja[0])

    def test_overfit_suspected(self):
        records = improved("dev") + unchanged("holdout", start=100)
        d = Evaluator().decide(records, BEFORE, AFTER, False)
        self.assertEqual(d.verdict, "reject")
        self.assertGreater(d.dev.ci[0], 0)
        self.assertLessEqual(d.holdout.ci[0], 0)
        self.assertTrue(any("過学習の疑い" in r for r in d.reasons_ja))

    def test_no_overfit_when_dev_also_flat(self):
        records = unchanged("dev") + unchanged("holdout", start=100)
        d = Evaluator().decide(records, BEFORE, AFTER, False)
        self.assertEqual(d.verdict, "reject")
        self.assertFalse(any("過学習" in r for r in d.reasons_ja))


class InconclusiveTests(unittest.TestCase):
    def test_truncated(self):
        d = Evaluator().decide(improved("holdout"), BEFORE, AFTER, truncated=True)
        self.assertEqual(d.verdict, "inconclusive")
        self.assertTrue(any("打ち切り" in r for r in d.reasons_ja))

    def test_too_few_holdout_pairs(self):
        d = Evaluator().decide(improved("dev") + improved("holdout", n=19, start=100), BEFORE, AFTER, False)
        self.assertEqual(d.verdict, "inconclusive")
        text = "\n".join(d.reasons_ja)
        self.assertIn("19", text)
        self.assertIn("20", text)

    def test_min_pairs_follows_rule(self):
        rule = DecisionRule(min_holdout_pairs=10)
        d = Evaluator().decide(improved("holdout", n=19), BEFORE, AFTER, False, rule)
        self.assertEqual(d.verdict, "adopt")
        self.assertEqual(d.rule, rule)

    def test_fingerprint_mismatch(self):
        records = improved("holdout")
        records[-1] = dataclasses.replace(records[-1], rules_fingerprint="other")
        d = Evaluator().decide(records, BEFORE, AFTER, False)
        self.assertEqual(d.verdict, "inconclusive")
        self.assertTrue(any("指紋" in r and "basic" in r for r in d.reasons_ja))

    def test_different_scenarios_may_have_different_fingerprints(self):
        records = improved("holdout", n=10) + improved("holdout", n=10, start=100, scenario="decisive",
                                                         fp="fp-decisive")
        self.assertEqual(Evaluator().decide(records, BEFORE, AFTER, False).verdict, "adopt")

    def test_all_reasons_listed(self):
        records = improved("holdout", n=5)
        records[0] = dataclasses.replace(records[0], rules_fingerprint="x")
        d = Evaluator().decide(records, BEFORE, AFTER, True)
        self.assertEqual(d.verdict, "inconclusive")
        self.assertEqual(len(d.reasons_ja), 3)


class ReproducibilityTests(unittest.TestCase):
    def test_same_records_and_rule_give_same_decision(self):
        records = improved("dev") + unchanged("holdout", start=100)
        rule = DecisionRule(max_anomaly_rate=0.1)
        first = Evaluator().decide(records, BEFORE, AFTER, False, rule)
        again = Evaluator().decide(list(records), BEFORE, AFTER, False, rule)
        self.assertEqual(first, again)
        shuffled = list(records)
        random.Random(5).shuffle(shuffled)
        self.assertEqual(Evaluator().decide(shuffled, BEFORE, AFTER, False, rule), first)

    def test_does_not_modify_input(self):
        records = improved("holdout")
        copy = list(records)
        Evaluator().decide(records, BEFORE, AFTER, False)
        self.assertEqual(records, copy)


if __name__ == "__main__":
    unittest.main()
