"""コンテナ内ボットの判断の仲介(SandboxedBot、3.1〜3.5)。

decide(obs) をコンテナとの1行1 JSON のやり取りに変換する。異常は SandboxDecisionError(kind) を送出するだけで、
エンジンの run_match がそれを bot_error として記録し待機に置き換える。行動の形の検証はエンジンが行う。

状態: Starting → Ready → (Halted) → Closed。Halted 以降はコンテナに送らず、毎回異常として送出する。
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable, Optional

from ..settings import RunLimits
from .protocol import ContainerExited, ContainerSession

logger = logging.getLogger("arena_runner")

# 異常の種類(SeatStats.anomaly_kinds のキー)
ANOMALY_KINDS = ("timeout", "garbage", "oversize", "error", "halted", "startup_failed")


# 1回の判断(または起動)で受け取ってよい、要求していない行(古い連番の応答・読めない行)の数の上限。
# 超えたら出力の氾濫としてコンテナを止める(ホスト側のキューは DockerSession が上限つきで持つ)。
MAX_UNREQUESTED_LINES = 16


class SandboxDecisionError(Exception):
    """コンテナ内ボットの判断の異常。kind は ANOMALY_KINDS のどれか。"""

    def __init__(self, kind: str, detail: str = "") -> None:
        self.kind = kind
        self.detail = detail
        super().__init__(f"{kind}: {detail}" if detail else kind)


class SandboxedBot:
    def __init__(self, session: ContainerSession, source: str, limits: RunLimits,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._session = session
        self._source = source
        self._limits = limits
        self._clock = clock
        self._seq = 0
        self._think = 0.0
        self._started = False
        self.ready = False
        self.halted = False
        self.halt_reason: Optional[str] = None   # startup_failed / budget_exceeded / exited / oversize / flood / closed
        self._closed = False

    @property
    def think_seconds(self) -> float:
        return self._think

    # --- 起動 -------------------------------------------------------------
    def start(self) -> bool:
        """load を送り、ready を startup_timeout_s まで待つ。失敗すればコンテナを止め Halted(startup_failed)。"""
        if self._started:
            return self.ready
        self._started = True
        try:
            self._session.send_line(json.dumps({"type": "load", "source": self._source}, ensure_ascii=False))
        except ContainerExited as e:
            self._halt("startup_failed", str(e))
            return False
        deadline = self._clock() + self._limits.startup_timeout_s
        noise = 0
        while True:
            remaining = deadline - self._clock()
            if remaining <= 0:
                self._halt("startup_failed", "起動の制限時間内に準備完了が届きませんでした")
                return False
            r = self._session.receive_line(remaining)
            if r.kind != "line":
                self._halt("startup_failed", f"起動中の {r.kind}")
                return False
            msg = _parse(r.line)
            if msg is None or msg.get("type") not in ("ready", "load_error"):
                noise += 1
                if noise > MAX_UNREQUESTED_LINES:
                    self._halt("startup_failed", "準備完了の前に要求していない行が多すぎます")
                    return False
                continue
            if msg.get("type") == "ready":
                self.ready = True
                return True
            if msg.get("type") == "load_error":
                self._halt("startup_failed", str(msg.get("error", ""))[:200])
                return False

    # --- 判断 -------------------------------------------------------------
    def decide(self, obs: Any) -> Any:
        if not self._started:
            self.start()
        if self.halted:
            raise SandboxDecisionError("startup_failed" if self.halt_reason == "startup_failed" else "halted",
                                       "コンテナは停止済みです")
        remaining_budget = self._limits.match_think_budget_s - self._think
        if remaining_budget <= 0:
            self._halt("budget_exceeded", "考える時間の合計が上限を超えました")
            raise SandboxDecisionError("halted", "考える時間の合計が上限を超えました")
        wait = min(self._limits.decision_timeout_s, remaining_budget)
        self._seq += 1
        seq = self._seq
        try:
            line = json.dumps({"type": "decide", "seq": seq, "obs": obs}, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            raise SandboxDecisionError("error", f"観測を JSON にできません({e})") from e
        t0 = self._clock()
        try:
            try:
                self._session.send_line(line)
            except ContainerExited as e:
                self._halt("exited", str(e))
                raise SandboxDecisionError("halted", "コンテナが終了しました") from e
            return self._await_reply(seq, t0 + wait)
        finally:
            self._think += max(0.0, self._clock() - t0)
            if not self.halted and self._think >= self._limits.match_think_budget_s:
                self._halt("budget_exceeded", "考える時間の合計が上限を超えました")

    def _await_reply(self, seq: int, deadline: float) -> Any:
        stale = 0
        while True:
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise SandboxDecisionError("timeout", "判断の制限時間内に応答がありませんでした")
            r = self._session.receive_line(remaining)
            if r.kind == "timeout":
                raise SandboxDecisionError("timeout", "判断の制限時間内に応答がありませんでした")
            if r.kind == "eof":
                self._halt("exited", "コンテナが終了しました")
                raise SandboxDecisionError("halted", "コンテナが終了しました")
            if r.kind == "oversize":
                self._halt("oversize", "応答が大きさの上限を超えました")
                raise SandboxDecisionError("oversize", "応答が大きさの上限を超えました")
            msg = _parse(r.line)
            if msg is None:
                raise SandboxDecisionError("garbage", "JSON のオブジェクトとして読めない応答です")
            msg_seq = msg.get("seq")
            if isinstance(msg_seq, int) and not isinstance(msg_seq, bool) and msg_seq < seq:
                stale += 1   # 遅れて届いた古い判断への応答は捨てる(多すぎれば氾濫として止める)
                if stale > MAX_UNREQUESTED_LINES:
                    self._halt("flood", "要求していない応答が多すぎます")
                    raise SandboxDecisionError("garbage", "要求していない応答が多すぎます(出力の氾濫)")
                continue
            kind = msg.get("type")
            if msg_seq != seq:
                raise SandboxDecisionError("garbage", f"連番が一致しない応答です(seq={msg_seq!r})")
            if kind == "action" and "action" in msg:
                return msg["action"]
            if kind == "error":
                raise SandboxDecisionError("error", str(msg.get("error", ""))[:200])
            raise SandboxDecisionError("garbage", f"行動として読めない応答です(type={kind!r})")

    # --- 停止 -------------------------------------------------------------
    def _halt(self, reason: str, detail: str) -> None:
        if self.halted:
            return
        self.halted = True
        self.halt_reason = reason
        logger.warning("コンテナ内のボットを停止しました(%s: %s)。", reason, detail)
        try:
            logger.debug("コンテナの標準エラーの末尾: %s", self._session.stderr_tail())
        except Exception:  # 診断用の情報が取れなくても停止は続ける
            pass
        self._close_session()

    def _close_session(self) -> None:
        if not self._closed:
            self._closed = True
            self._session.close()

    def close(self) -> None:
        """停止と削除(冪等)。以降の判断は送らず停止済みの異常になる。"""
        if not self.halted:
            self.halted = True
            self.halt_reason = "closed"
        self._close_session()


def _parse(line: Optional[str]) -> Optional[dict]:
    try:
        msg = json.loads(line or "")
    except ValueError:
        return None
    return msg if isinstance(msg, dict) else None
