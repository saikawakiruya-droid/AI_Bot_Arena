"""指標と信頼区間の集計(Wilson 区間・ボットの指標・対応のある差)。

- エンジンの異常(engine_error)のある記録は集計から除く(5.7)
- 得点率は勝ち1・引き分け0.5。区間は成功数「勝ち + 0.5×引き分け」で Wilson を使う近似
- 対応のある差は同じ pair_key(相手の版|シナリオ|シード|挑戦者の陣営)の得点の差(修正後 − 修正前)。
  区間は正規近似(平均 ± z×標準偏差/√n)。対が2未満なら区間なし(9.2)
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from .types import BotRef, MatchRecord

By = Literal["all", "opponent", "scenario", "seat"]
_BY_VALUES = ("all", "opponent", "scenario", "seat")


@dataclass(frozen=True)
class BotMetrics:
    games: int
    wins: int
    losses: int
    draws: int
    win_rate: float
    win_rate_ci: tuple[float, float]
    score_rate: float                       # 勝ち1・引き分け0.5
    score_rate_ci: tuple[float, float]
    avg_damage_dealt: float
    avg_damage_taken: float
    resource_efficiency: float | None       # 与ダメージ合計 / 使った資金合計。資金0は None(算出不可)
    invalid_action_rate: float              # 無効な行動の数 / 行動の数
    anomaly_rate: float                     # ボットの異常の数 / 判断の数(行動の数)


@dataclass(frozen=True)
class PairedDiff:
    pairs: int
    mean: float
    ci: tuple[float, float] | None          # pairs < 2 は None


def wilson(successes: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """割合の Wilson スコア区間。n == 0 は (0.0, 1.0)。"""
    if n <= 0:
        return (0.0, 1.0)
    p = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(max(0.0, p * (1 - p) / n + z2 / (4 * n * n))) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _seats_of(record: MatchRecord, bot: BotRef) -> list[int]:
    return [s for s in (0, 1) if record.spec.seats[s] == bot]


def _score(winner: int | None, seat: int) -> float:
    if winner is None:
        return 0.5
    return 1.0 if winner == seat else 0.0


class _Acc:
    def __init__(self) -> None:
        self.games = self.wins = self.losses = self.draws = 0
        self.dealt = self.taken = self.spent = self.actions = self.invalid = self.anomalies = 0

    def add(self, record: MatchRecord, seat: int) -> None:
        self.games += 1
        if record.winner is None:
            self.draws += 1
        elif record.winner == seat:
            self.wins += 1
        else:
            self.losses += 1
        s = record.seats[seat]
        self.dealt += s.damage_dealt
        self.taken += s.damage_taken
        self.spent += s.spent
        self.actions += s.actions
        self.invalid += s.invalid
        self.anomalies += s.anomalies

    def metrics(self) -> BotMetrics:
        n = self.games
        score = self.wins + 0.5 * self.draws
        return BotMetrics(
            games=n, wins=self.wins, losses=self.losses, draws=self.draws,
            win_rate=self.wins / n if n else 0.0, win_rate_ci=wilson(self.wins, n),
            score_rate=score / n if n else 0.0, score_rate_ci=wilson(score, n),
            avg_damage_dealt=self.dealt / n if n else 0.0,
            avg_damage_taken=self.taken / n if n else 0.0,
            resource_efficiency=self.dealt / self.spent if self.spent > 0 else None,
            invalid_action_rate=self.invalid / self.actions if self.actions else 0.0,
            anomaly_rate=self.anomalies / self.actions if self.actions else 0.0)


def summarize(records: list[MatchRecord], bot: BotRef, by: By = "all") -> dict[str, BotMetrics]:
    """bot の指標を集計する。by で相手(版の表記)・シナリオ・陣営の位置("0"/"1")ごとに分ける(8.6)。

    by="all" は試合が無くても {"all": 試合数0の指標} を返す。分割では試合のある区分だけを返す。
    """
    if by not in _BY_VALUES:
        raise ValueError(f"by は {', '.join(_BY_VALUES)} のいずれか: {by!r}")
    groups: dict[str, _Acc] = defaultdict(_Acc)
    if by == "all":
        groups["all"] = _Acc()
    for r in records:
        if r.engine_error is not None:
            continue
        for seat in _seats_of(r, bot):
            if by == "all":
                key = "all"
            elif by == "opponent":
                key = str(r.spec.seats[1 - seat])
            elif by == "scenario":
                key = r.spec.scenario
            else:
                key = str(seat)
            groups[key].add(r, seat)
    return {k: acc.metrics() for k, acc in sorted(groups.items())}


def challenger_summary(records: list[MatchRecord], bot: BotRef) -> BotMetrics:
    """bot が挑戦者(pair_key の最後の項目の陣営)として出た試合だけの指標。

    改善前後の比較で、修正前・修正後が相手として出た試合(条件の組の相手に含まれる場合)を判定の率に混ぜない。
    """
    acc = _Acc()
    for r in records:
        if r.engine_error is not None:
            continue
        try:
            seat = int(r.spec.pair_key.rsplit("|", 1)[-1])
        except ValueError:
            continue
        if seat in (0, 1) and r.spec.seats[seat] == bot:
            acc.add(r, seat)
    return acc.metrics()


def _challenger_seat(record: MatchRecord, before: BotRef, after: BotRef) -> int | None:
    """pair_key の最後の項目(挑戦者の陣営)から挑戦者の陣営を得る。読めなければ版で探す。"""
    try:
        seat = int(record.spec.pair_key.rsplit("|", 1)[-1])
        if seat in (0, 1) and record.spec.seats[seat] in (before, after):
            return seat
    except ValueError:
        pass
    for seat in (0, 1):
        if record.spec.seats[seat] in (before, after):
            return seat
    return None


def paired_diff(records: list[MatchRecord], before: BotRef, after: BotRef, split: str,
                z: float = 1.96) -> PairedDiff:
    """split の記録で、同じ pair_key の得点の差(after − before)の平均と区間を出す(9.2)。"""
    scores: dict[BotRef, dict[str, list[float]]] = {before: defaultdict(list), after: defaultdict(list)}
    for r in records:
        if r.spec.split != split or r.engine_error is not None:
            continue
        seat = _challenger_seat(r, before, after)
        if seat is None:
            continue
        scores[r.spec.seats[seat]][r.spec.pair_key].append(_score(r.winner, seat))
    keys = sorted(set(scores[before]) & set(scores[after]))
    diffs = [sum(scores[after][k]) / len(scores[after][k]) - sum(scores[before][k]) / len(scores[before][k])
             for k in keys]
    n = len(diffs)
    if n == 0:
        return PairedDiff(0, 0.0, None)
    mean = sum(diffs) / n
    if n < 2:
        return PairedDiff(n, mean, None)
    sd = math.sqrt(sum((d - mean) ** 2 for d in diffs) / (n - 1))
    half = z * sd / math.sqrt(n)
    return PairedDiff(n, mean, (mean - half, mean + half))
