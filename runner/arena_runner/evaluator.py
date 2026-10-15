"""改善前後の比較と採用判定(DecisionRule, Decision, Evaluator)。

判定は記録と規則だけから決まる純粋な計算で、保存した記録から同じ判定を再現できる(9.7)。
1. 判定不能(9.6): 打ち切り、未使用条件の対の数 < min_holdout_pairs、シナリオ内のルールの値の指紋の不一致
2. 採用(9.3): 未使用条件の差の区間の下限 > 0、修正後の無効行動率 ≤ 修正前 + 許容、修正後の異常の率 ≤ 上限
3. 却下(9.4, 9.5): 満たさない条件をすべて理由に並べる。開発用だけで有意に改善していれば「過学習の疑い」
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from .metrics import BotMetrics, PairedDiff, challenger_summary, paired_diff
from .types import BotRef, MatchRecord

Verdict = Literal["adopt", "reject", "inconclusive"]

_EPS = 1e-12   # 率の比較の丸め誤差の許容
OVERFIT_REASON = "過学習の疑い: 開発用の条件では改善したが、未使用条件では有意な改善がない"


@dataclass(frozen=True)
class DecisionRule:
    min_holdout_pairs: int = 20
    max_invalid_rate_increase: float = 0.01    # 修正後 − 修正前 の無効行動率の許容
    max_anomaly_rate: float = 0.05             # 修正後の異常の率の上限
    z: float = 1.96


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reasons_ja: list[str]
    rule: DecisionRule
    dev: PairedDiff | None
    holdout: PairedDiff | None
    before_metrics: BotMetrics
    after_metrics: BotMetrics


def _significant(diff: PairedDiff) -> bool:
    return diff.ci is not None and diff.ci[0] > 0


def _lower_text(diff: PairedDiff) -> str:
    return "区間なし" if diff.ci is None else f"{diff.ci[0]:.3f}"


def _fingerprint_conflicts(records: list[MatchRecord]) -> list[str]:
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in records:
        found[(r.spec.game, r.spec.scenario)].add(r.rules_fingerprint)
    return [f"{game}/{scenario}" for (game, scenario), fps in sorted(found.items()) if len(fps) > 1]


class Evaluator:
    def decide(self, records: list[MatchRecord], before: BotRef, after: BotRef, truncated: bool,
               rule: DecisionRule = DecisionRule()) -> Decision:
        dev = paired_diff(records, before, after, "dev", z=rule.z)
        holdout = paired_diff(records, before, after, "holdout", z=rule.z)
        # 率の判定は挑戦者として出た試合だけで行う(相手として出た試合を混ぜない)
        before_m = challenger_summary(records, before)
        after_m = challenger_summary(records, after)

        def decision(verdict: Verdict, reasons: list[str]) -> Decision:
            return Decision(verdict, reasons, rule, dev, holdout, before_m, after_m)

        # 判定不能(9.6)
        unknown: list[str] = []
        if truncated:
            unknown.append("結果が打ち切り(最大の実行時間を超えた)のため、すべての試合が揃っていない")
        if holdout.pairs < rule.min_holdout_pairs:
            unknown.append(f"未使用条件の比較できる対の数 {holdout.pairs} が、判定に必要な最小数 "
                           f"{rule.min_holdout_pairs} に満たない")
        conflicts = _fingerprint_conflicts(records)
        if conflicts:
            unknown.append(f"エンジンのルールの値の指紋が試合の間で異なる(シナリオ: {', '.join(conflicts)})")
        if unknown:
            return decision("inconclusive", unknown)

        # 採用の条件(9.3)
        failed: list[str] = []
        if not _significant(holdout):
            failed.append(f"未使用条件の得点の差の区間の下限 {_lower_text(holdout)} が0より大きくない"
                          f"(差の平均 {holdout.mean:.3f}、対の数 {holdout.pairs})")
        allowed_invalid = before_m.invalid_action_rate + rule.max_invalid_rate_increase
        if after_m.invalid_action_rate > allowed_invalid + _EPS:
            failed.append(f"修正後の無効行動率 {after_m.invalid_action_rate:.4f} が、修正前 "
                          f"{before_m.invalid_action_rate:.4f} + 許容 {rule.max_invalid_rate_increase} を超える")
        if after_m.anomaly_rate > rule.max_anomaly_rate + _EPS:
            failed.append(f"修正後のボットの異常の率 {after_m.anomaly_rate:.4f} が上限 {rule.max_anomaly_rate} を超える")
        if failed:
            if _significant(dev) and not _significant(holdout):   # 9.5
                failed.append(OVERFIT_REASON)
            return decision("reject", failed)

        return decision("adopt", [
            f"未使用条件の得点の差の区間の下限 {_lower_text(holdout)} が0より大きい"
            f"(差の平均 {holdout.mean:.3f}、対の数 {holdout.pairs})",
            f"修正後の無効行動率 {after_m.invalid_action_rate:.4f} が許容内(修正前 {before_m.invalid_action_rate:.4f})",
            f"修正後のボットの異常の率 {after_m.anomaly_rate:.4f} が上限 {rule.max_anomaly_rate} 以内",
        ])
