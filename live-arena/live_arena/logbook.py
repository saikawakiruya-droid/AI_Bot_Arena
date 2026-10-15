"""ログ帳: 試合内の連番つきの記録(判断・イベント・介入・エージェント・system)、履歴、購読者。

追記は試合スレッドだけが行い、読み取り(since / entries / last_seq)は任意のスレッドから行える。
購読者は追記と同時に(追記したスレッドで)呼ばれ、その時点で記録はすでに履歴に入っている。
"""
import threading
from dataclasses import asdict, dataclass
from typing import Callable, Literal, Optional

LogKind = Literal["decision", "event", "intervention", "agent", "system"]
LOG_KINDS = ("decision", "event", "intervention", "agent", "system")


@dataclass(frozen=True)
class LogEntry:
    seq: int                      # 試合内の連番(1始まり)。SSE の id に使う
    kind: str                     # LOG_KINDS のいずれか
    tick: int
    player: Optional[int]         # 陣営に関係しないものは None
    text: str                     # 日本語の表示文
    decision_id: Optional[str]    # decision: 自身 / event: 由来する判断(由来しなければ None)/ agent: 対象の判断
    data: dict                    # kind ごとの機械可読な中身

    def to_dict(self):
        """JSON にできる辞書(試合ログの1行・配信の中身)。"""
        return asdict(self)


class LogBook:
    def __init__(self):
        self._entries = []
        self._subscribers = []
        self._lock = threading.Lock()
        self.subscriber_errors = []   # 購読者が投げた例外(追記は止めない)

    def append(self, kind, tick, player, text, decision_id, data) -> LogEntry:
        if kind not in LOG_KINDS:
            raise ValueError(f"ログの種類「{kind}」はありません。選べる値: {', '.join(LOG_KINDS)}")
        with self._lock:
            entry = LogEntry(seq=len(self._entries) + 1, kind=kind, tick=tick, player=player, text=text,
                             decision_id=decision_id, data=dict(data or {}))
            self._entries.append(entry)
            subscribers = list(self._subscribers)
        for fn in subscribers:
            try:
                fn(entry)
            except Exception as e:  # 購読者の失敗で試合の記録を止めない
                with self._lock:
                    self.subscriber_errors.append(f"{type(e).__name__}: {e}")
        return entry

    def since(self, seq):
        """seq より後のすべての記録(seq=0 なら全件)。"""
        with self._lock:
            return list(self._entries[max(0, seq):])

    def entries(self):
        with self._lock:
            return list(self._entries)

    def last_seq(self):
        with self._lock:
            return len(self._entries)

    def subscribe(self, fn: Callable[[LogEntry], None]) -> None:
        with self._lock:
            self._subscribers.append(fn)

    def unsubscribe(self, fn: Callable[[LogEntry], None]) -> None:
        with self._lock:
            if fn in self._subscribers:
                self._subscribers.remove(fn)
