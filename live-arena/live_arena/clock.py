"""時刻と待機の差し替え口。

試合スレッドは Clock.wait で「起こされるか期限が来るまで」待つ。テストでは FakeClock を使い、
期限つきの待ちは時刻を進めて即座に戻るので、壁時計の時間をかけずに速さの計算を確かめられる。
"""
import threading
import time
from typing import Optional, Protocol


class Clock(Protocol):
    def now(self) -> float:
        """単調増加の秒。"""

    def wait(self, wake: threading.Event, timeout: Optional[float]) -> bool:
        """wake が立つか timeout 秒経つまで待つ。wake が立てば True(wake はクリアしない)。"""


class RealClock:
    """壁時計(time.monotonic と Event.wait)。"""

    def now(self):
        return time.monotonic()

    def wait(self, wake, timeout):
        return wake.wait(timeout)


class FakeClock:
    """テスト用の時計。

    - wait(wake, 数値): wake が立っていれば時刻を進めず True。そうでなければ時刻を timeout 進めて即座に False。
    - wait(wake, None): 本当に wake が立つまで待つ(時刻は進めない)。
    """

    def __init__(self, start=0.0):
        self._now = float(start)
        self._lock = threading.Lock()

    def now(self):
        with self._lock:
            return self._now

    def advance(self, seconds):
        if seconds < 0:
            raise ValueError("時刻を戻すことはできません")
        with self._lock:
            self._now += seconds

    def wait(self, wake, timeout):
        if wake.is_set():
            return True
        if timeout is None:
            return wake.wait()
        self.advance(max(0.0, timeout))
        return False
