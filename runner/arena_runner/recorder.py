"""SeatRecorder: 陣営ごとに行動・無効な行動・使った資金・ボットの異常を記録するボットの包み。

エンジンの run_match に渡すボットをこれで包む。decide は内側に委ね、例外なら種類
(例外の kind 属性が ANOMALY_KINDS のいずれかならそれ、それ以外は error)を異常として数えて
そのまま再送出する。エンジンはそれを bot_error として記録し待機に置き換える(3.6)。
"""
from __future__ import annotations

from typing import Any

from .types import ANOMALY_KINDS, SeatStats


class SeatRecorder:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self._actions = 0
        self._invalid = 0
        self._spent = 0
        self._anomaly_kinds: dict[str, int] = {}

    def decide(self, obs: dict) -> Any:
        try:
            return self.inner.decide(obs)
        except Exception as e:
            kind = getattr(e, "kind", None)
            if kind not in ANOMALY_KINDS:
                kind = "error"
            self._anomaly_kinds[kind] = self._anomaly_kinds.get(kind, 0) + 1
            raise

    def on_events(self, events: list) -> None:
        hook = getattr(self.inner, "on_events", None)
        if hook is not None:
            hook(events)

    def on_action_result(self, result: dict) -> None:
        """行動数・無効数(valid が偽)・使った資金(max(0, money_before - money_after))を数える(8.4, 8.5)。"""
        self._actions += 1
        if not result.get("valid", True):
            self._invalid += 1
        self._spent += max(0, int(result.get("money_before", 0)) - int(result.get("money_after", 0)))
        hook = getattr(self.inner, "on_action_result", None)
        if hook is not None:
            hook(result)

    def stats(self, damage_dealt: int, damage_taken: int) -> SeatStats:
        return SeatStats(actions=self._actions, invalid=self._invalid, spent=self._spent,
                         damage_dealt=damage_dealt, damage_taken=damage_taken,
                         anomalies=sum(self._anomaly_kinds.values()),
                         anomaly_kinds=dict(self._anomaly_kinds))
