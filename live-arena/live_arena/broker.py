"""配信の中継(SseBroker): ログ帳の記録と状態を、接続ごとに SSE の形で送る。

送るもの(design.md「SseBroker」):
- `event: reset` / `data: {"match_id": int}` — 接続直後と新しい試合の開始時
- `id: <match_id>:<seq>` / `event: log` / `data: LogEntry` — 欠けなく全件、発生順
- `event: state` / `data: Snapshot` — 接続ごとに最新のみ、最短 50ms 間隔にまとめる
- `: ping` — 15 秒ごとの心拍(何も送らない時間が続いたとき)

再接続: `Last-Event-ID` の match_id が現在の試合と同じなら seq より後だけ、違えば reset と全件を送る。
配信の失敗(切断)はその接続だけを閉じる。

使い方: 試合スレッドが `attach(match_id, logbook)`(新しい試合)と `publish_state(snapshot)` を呼ぶ。
HTTP ハンドラのスレッドは `connect(last_event_id)` で接続を作り、`serve(write)` で送信ループを回す。
送信ループを使わずに `poll()` で「今送るべきもの」を取り出すこともできる(テスト用)。
"""
import json
import threading
import time

STATE_MIN_INTERVAL = 0.05     # 状態フレームの最短間隔(秒)
HEARTBEAT_SECONDS = 15.0      # 何も送らない時間がこれだけ続いたら心拍を送る
PING = ": ping\n\n"


def format_message(event, data, event_id=None):
    """SSE の1メッセージ(末尾の空行まで)。data は1行の JSON にする。"""
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def parse_last_event_id(value):
    """`<match_id>:<seq>` を (match_id, seq) にする。形が違えば None。"""
    if not value:
        return None
    parts = str(value).strip().split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


class SseClient:
    """1つの接続。送った位置(試合・seq)・状態・心拍の時刻を持つ。送信は1つのスレッドから行う。"""

    def __init__(self, broker, match_id, seq, now):
        self._broker = broker
        self._match_id = match_id     # 送り済みの試合(None なら次に reset を送る)
        self._seq = seq               # その試合で送り済みの最後の seq
        self._state_version = 0
        self._last_state_at = None
        self._last_write_at = now
        self._seen_version = -1
        self.closed = False

    def poll(self):
        """今送るべきメッセージ(文字列)の列。reset → log → state → 心拍の順。"""
        if self.closed:
            return []
        broker = self._broker
        now = broker._clock()
        with broker._cond:
            self._seen_version = broker._version
            match_id, book = broker._match_id, broker._book
            state, state_version = broker._state, broker._state_version
        out = []
        if book is not None:
            if self._match_id != match_id:
                out.append(format_message("reset", {"match_id": match_id}))
                self._match_id, self._seq = match_id, 0
            for entry in book.since(self._seq):
                out.append(format_message("log", entry.to_dict(), event_id=f"{match_id}:{entry.seq}"))
                self._seq = entry.seq
        if state_version > self._state_version and self._state_due(now) <= 0:
            out.append(format_message("state", state))
            self._state_version, self._last_state_at = state_version, now
        if not out and now - self._last_write_at >= HEARTBEAT_SECONDS:
            out.append(PING)
        if out:
            self._last_write_at = now
        return out

    def _state_due(self, now):
        if self._last_state_at is None:
            return 0.0
        return self._last_state_at + STATE_MIN_INTERVAL - now

    def next_due(self):
        """次に時刻の都合で送るもの(まとめた状態・心拍)までの秒数。"""
        now = self._broker._clock()
        due = self._last_write_at + HEARTBEAT_SECONDS - now
        with self._broker._cond:
            pending_state = self._broker._state_version > self._state_version
        if pending_state:
            due = min(due, self._state_due(now))
        return max(0.0, due)

    def wait(self, timeout):
        """新しい記録・状態・試合・切断のどれかが起きるか、timeout 秒たつまで待つ。"""
        cond = self._broker._cond
        with cond:
            cond.wait_for(lambda: self.closed or self._broker._version != self._seen_version, timeout)

    def serve(self, write):
        """接続が閉じられるまで送り続ける。write(bytes) が例外を出したら(切断)この接続だけを閉じる。"""
        while not self.closed:
            try:
                for message in self.poll():
                    write(message.encode("utf-8"))
            except Exception:
                self.close()
                return
            self.wait(self.next_due())

    def close(self):
        self._broker._remove(self)


class SseBroker:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._cond = threading.Condition()
        self._version = 0             # 何かが変わるたびに増える(待っている接続を起こす)
        self._match_id = None
        self._book = None
        self._state = None
        self._state_version = 0
        self._clients = []

    # --- 試合スレッドから ---
    def attach(self, match_id, logbook):
        """新しい試合のログ帳に付け替える(接続中のすべてに reset と新しい記録が届く)。"""
        with self._cond:
            old = self._book
            self._match_id, self._book = match_id, logbook
            self._bump()
        if old is not None:
            old.unsubscribe(self._on_entry)
        logbook.subscribe(self._on_entry)

    def publish_state(self, snapshot):
        """最新の状態を置き換える(各接続は最新だけを最短 50ms 間隔で送る)。"""
        with self._cond:
            self._state = snapshot
            self._state_version += 1
            self._bump()

    def _on_entry(self, entry):
        with self._cond:
            self._bump()

    # --- HTTP ハンドラのスレッドから ---
    def connect(self, last_event_id=None):
        """接続を作る。last_event_id が現在の試合の範囲内なら、その seq より後から送る。"""
        resume = parse_last_event_id(last_event_id)
        with self._cond:
            match_id, book = self._match_id, self._book
        start_match, start_seq = None, 0
        if resume is not None and book is not None and resume[0] == match_id and resume[1] <= book.last_seq():
            start_match, start_seq = resume
        client = SseClient(self, start_match, start_seq, self._clock())
        with self._cond:
            self._clients.append(client)
        return client

    def clients(self):
        with self._cond:
            return list(self._clients)

    def close(self):
        """すべての接続を閉じ、ログ帳の購読をやめる。"""
        for client in self.clients():
            client.close()
        with self._cond:
            book, self._book = self._book, None
        if book is not None:
            book.unsubscribe(self._on_entry)

    def _remove(self, client):
        with self._cond:
            client.closed = True
            if client in self._clients:
                self._clients.remove(client)
            self._bump()

    def _bump(self):
        self._version += 1
        self._cond.notify_all()
