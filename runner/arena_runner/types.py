"""runner の各層が共有する値の型(すべて変更不可)。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from .errors import ConfigError

BotKind = Literal["builtin", "script"]
BOT_KINDS: tuple[str, ...] = ("builtin", "script")
Split = Literal["dev", "holdout", "free"]

# 異常の種類(SeatStats.anomaly_kinds のキー)
ANOMALY_KINDS: tuple[str, ...] = ("timeout", "garbage", "oversize", "error", "halted", "startup_failed")

_REF_RE = re.compile(r"^(builtin|script):([A-Za-z0-9_\-]+)@([1-9][0-9]*)$")
_REF_EXAMPLE = "例: builtin:rush@1 / script:my_bot@3"


@dataclass(frozen=True)
class BotRef:
    """ボットの版を一意に指す。表記は "builtin:rush@1" / "script:my_bot@3"。"""

    kind: BotKind
    name: str
    version: int

    def __str__(self) -> str:
        return f"{self.kind}:{self.name}@{self.version}"

    @classmethod
    def parse(cls, text: str) -> "BotRef":
        """表記を BotRef にする。不正な表記は ConfigError(正しい表記の例つき)。"""
        m = _REF_RE.match(text) if isinstance(text, str) else None
        if m is None:
            raise ConfigError(
                f"ボットの版の表記が正しくありません: {text!r}。",
                f"「種類:名前@版」の形で指定してください(種類は builtin か script、版は1以上の整数。{_REF_EXAMPLE})。")
        return cls(m.group(1), m.group(2), int(m.group(3)))  # type: ignore[arg-type]


@dataclass(frozen=True)
class MatchSpec:
    index: int                       # 計画内の通し番号(結果の並びの基準)
    game: str
    scenario: str
    seed: int
    seats: tuple[BotRef, BotRef]     # 陣営0, 陣営1
    split: Split                     # free は条件の組を使わない総当たり
    pair_key: str                    # 比較の対応づけ: 相手の版|シナリオ|シード|挑戦者の陣営


@dataclass(frozen=True)
class SeatStats:
    actions: int = 0
    invalid: int = 0
    spent: int = 0
    damage_dealt: int = 0
    damage_taken: int = 0
    anomalies: int = 0
    anomaly_kinds: dict[str, int] = field(default_factory=dict)   # ANOMALY_KINDS のいずれか→回数


@dataclass(frozen=True)
class MatchRecord:
    spec: MatchSpec
    winner: int | None
    ticks: int
    seats: tuple[SeatStats, SeatStats]
    rules_fingerprint: str
    replay_path: str | None          # dev / free のみ。holdout は常に None
    engine_error: str | None         # リプレイの検証に失敗した場合など(集計から除く)


@dataclass(frozen=True)
class TournamentResult:
    records: list[MatchRecord]
    truncated: bool                  # 最大の実行時間で打ち切った
    elapsed_s: float
