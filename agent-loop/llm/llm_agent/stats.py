"""判断の記録の集計(要件 5.4)。

率の分母は判断数(0件なら 0.0)。エンジンでの無効の率は結果の通知がある判断だけを分母にし、
通知が1件も無ければ None。生成速度はトークン数と生成時間の両方がある判断だけで求める。
"""
import dataclasses
import statistics
from dataclasses import dataclass
from typing import Iterable, Optional

from .bot import OUTCOMES, DecisionRecord


@dataclass(frozen=True)
class DecisionStats:
    decisions: int
    latency_mean_ms: Optional[float]
    latency_median_ms: Optional[float]
    latency_max_ms: Optional[int]
    outcome_counts: dict               # OUTCOMES の全キー(0 を含む)
    malformed_rate: float              # malformed / 判断数
    failure_rate: float                # ok 以外 / 判断数
    wait_rate: float                   # 待機を返した判断 / 判断数
    engine_invalid_rate: Optional[float]   # 無効 / 結果の通知がある判断
    tokens_per_s: Optional[float]      # 生成トークン数の合計 / 生成時間の合計 × 1000
    mean_prompt_tokens: Optional[float]
    mean_eval_tokens: Optional[float]

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["outcome_counts"] = dict(self.outcome_counts)
        return d


def _mean(values) -> Optional[float]:
    return float(statistics.fmean(values)) if values else None


def summarize_decisions(records: Iterable[DecisionRecord]) -> DecisionStats:
    records = list(records)
    n = len(records)
    latencies = [r.latency_ms for r in records]
    counts = {o: 0 for o in OUTCOMES}
    for r in records:
        counts[r.outcome] = counts.get(r.outcome, 0) + 1
    notified = [r.engine_valid for r in records if r.engine_valid is not None]
    timed = [(r.eval_tokens, r.eval_ms) for r in records if r.eval_tokens is not None and r.eval_ms is not None]
    total_ms = sum(ms for _, ms in timed)

    def rate(k: int) -> float:
        return k / n if n else 0.0

    return DecisionStats(
        decisions=n,
        latency_mean_ms=_mean(latencies),
        latency_median_ms=float(statistics.median(latencies)) if latencies else None,
        latency_max_ms=max(latencies) if latencies else None,
        outcome_counts=counts,
        malformed_rate=rate(counts["malformed"]),
        failure_rate=rate(n - counts["ok"]),
        wait_rate=rate(sum(1 for r in records if r.waited)),
        engine_invalid_rate=(sum(1 for v in notified if v is False) / len(notified)) if notified else None,
        tokens_per_s=(sum(t for t, _ in timed) / total_ms * 1000) if total_ms > 0 else None,
        mean_prompt_tokens=_mean([r.prompt_tokens for r in records if r.prompt_tokens is not None]),
        mean_eval_tokens=_mean([r.eval_tokens for r in records if r.eval_tokens is not None]),
    )
