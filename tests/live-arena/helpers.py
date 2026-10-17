"""live-arena のテスト共通部品。

- 読み込みパスの設定: live-arena・play-console・各ノードのフォルダを sys.path に足す。
- GatedAgent: テストが応答のタイミングを決められるテスト用エージェント。
"""
import pathlib
import queue
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIVE_DIR = ROOT / "live-arena"
NODE_DIRS = ("arena-interface", "game-battlecats", "game-battlecats/mock", "game-clash", "game-clash/mock", "agent-loop/mock", "agent-loop/llm",
             "play-console")

for _p in (LIVE_DIR, *(ROOT / d for d in NODE_DIRS)):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

WAIT = {"action": "wait"}


class GatedAgent:
    """decide(obs) が、テストが release() するまで戻らないエージェント。

    - 呼ばれた観測は calls に順に記録し、wait_called(n) で n 回目の呼び出しを待てる。
    - release(action) で1回分の応答を解放する。error を渡すとその例外を投げる。
    - 解放が gate_timeout 秒来なければ TimeoutError(テストが固まらないようにするため)。
    """

    def __init__(self, gate_timeout=5.0):
        self.calls = []
        self.gate_timeout = gate_timeout
        self._replies = queue.Queue()
        self._cond = threading.Condition()

    def decide(self, obs):
        with self._cond:
            self.calls.append(obs)
            self._cond.notify_all()
        try:
            action, error = self._replies.get(timeout=self.gate_timeout)
        except queue.Empty:
            raise TimeoutError("GatedAgent: 応答が解放されませんでした") from None
        if error is not None:
            raise error
        return action

    def release(self, action=WAIT, error=None):
        """次の(または待っている)decide の応答を1回分解放する。"""
        self._replies.put((action, error))

    def wait_called(self, n=1, timeout=5.0):
        """decide が通算 n 回呼ばれるまで待つ。間に合えば True。"""
        with self._cond:
            return self._cond.wait_for(lambda: len(self.calls) >= n, timeout)


def drive_session(session, inbox, now=0.0, timeout=5.0):
    """試合スレッドの代わりに ArenaSession を最後まで同期的に回し、MatchResult を返す。

    判断点を開く前に受信箱に届いている応答をすべて渡し(リアルタイムの応答)、同期の判断は
    応答が届くまで受信箱を待つ。承認・人間の入力は扱わない(エージェントの操作者向け)。
    """
    while not session.finished():
        if session.at_decision_point() and not session.decision_open():
            while True:
                try:
                    session.handle_reply(inbox.get_nowait(), now)
                except queue.Empty:
                    break
            session.open_decision_point(now)
        while session.decision_open() and not session.try_resolve(now):
            session.handle_reply(inbox.get(timeout=timeout), now)
        session.advance_tick()
    return session.finish()


def strip_cause(events):
    """イベントから由来(cause)を除いた複製。"""
    return [{k: v for k, v in ev.items() if k != "cause"} for ev in events]


class ServerHarness:
    """LiveServer を 127.0.0.1 の空きポートで起動し、テストの終わりに必ず止める。

    時計は既定で FakeClock(最速の試合を壁時計の時間をかけずに進める)。保存先は一時フォルダ。
    request / get_json / post_json で HTTP、open_stream で SSE を読む(どれもタイムアウトつき)。
    """

    def __init__(self, test, clock=None, make_agents=None):
        import tempfile

        from live_arena.clock import FakeClock
        from live_arena.server import create_server

        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.out_dir = tmp.name
        self.clock = clock or FakeClock()
        self.server = create_server(self.out_dir, port=0, clock=self.clock, make_agents=make_agents,
                                    now_label=lambda: "test")
        self.server.start()
        test.addCleanup(self.server.close)     # 一時フォルダの片付けより先に止める
        self.port = self.server.port
        self.host = f"127.0.0.1:{self.port}"

    def request(self, method, path, body=None, headers=None, host=None, timeout=5.0):
        """(status, headers(dict, 小文字のキー), 本文の bytes) を返す。body が dict なら JSON にする。"""
        import http.client
        import json as _json

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", self.host if host is None else host)
            hdrs = dict(headers or {})
            if isinstance(body, (dict, list)):
                body = _json.dumps(body).encode("utf-8")
                hdrs.setdefault("Content-Type", "application/json")
            elif isinstance(body, str):
                body = body.encode("utf-8")
            if body is not None:
                hdrs.setdefault("Content-Length", str(len(body)))
            for k, v in hdrs.items():
                conn.putheader(k, v)
            conn.endheaders(body)
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
        finally:
            conn.close()

    def get_json(self, path):
        import json as _json
        status, headers, data = self.request("GET", path)
        return status, _json.loads(data.decode("utf-8"))

    def post_json(self, path, body):
        import json as _json
        status, headers, data = self.request("POST", path, body)
        return status, _json.loads(data.decode("utf-8"))

    def open_stream(self, last_event_id=None, timeout=5.0):
        return SseReader(self.port, self.host, last_event_id, timeout)

    def wait_state(self, pred, timeout=5.0):
        """GET /api/state が pred を満たすまで待つ。満たした Snapshot を返す(間に合わなければ AssertionError)。"""
        import time as _time
        end = _time.monotonic() + timeout
        snap = None
        while _time.monotonic() < end:
            _, snap = self.get_json("/api/state")
            if pred(snap):
                return snap
            _time.sleep(0.01)
        raise AssertionError(f"状態が条件を満たしませんでした: {snap and snap.get('run_state')}")


class SseReader:
    """SSE を1メッセージずつ読む(ソケットのタイムアウトつき)。心拍(コメント行)は飛ばす。"""

    def __init__(self, port, host, last_event_id=None, timeout=5.0):
        import http.client
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        self.conn.putrequest("GET", "/api/stream", skip_host=True, skip_accept_encoding=True)
        self.conn.putheader("Host", host)
        self.conn.putheader("Accept", "text/event-stream")
        if last_event_id is not None:
            self.conn.putheader("Last-Event-ID", last_event_id)
        self.conn.endheaders()
        self.resp = self.conn.getresponse()
        self.status = self.resp.status
        self.headers = {k.lower(): v for k, v in self.resp.getheaders()}

    def next(self):
        """次のメッセージ {"id", "event", "data"(JSON を解釈したもの)}。"""
        import json as _json
        msg = {"id": None, "event": "message", "data": None}
        lines = []
        while True:
            raw = self.resp.fp.readline()
            if not raw:
                raise EOFError("配信が閉じられました")
            line = raw.decode("utf-8").rstrip("\r\n")
            if line == "":
                if lines:
                    msg["data"] = _json.loads("\n".join(lines))
                    return msg
                continue
            if line.startswith(":"):
                continue
            key, _, value = line.partition(": ")
            if key == "data":
                lines.append(value)
            elif key in ("id", "event"):
                msg[key] = value

    def until(self, pred, limit=500):
        """pred を満たすメッセージまで読み、途中を含めた列を返す。"""
        seen = []
        for _ in range(limit):
            m = self.next()
            seen.append(m)
            if pred(m):
                return seen
        raise AssertionError("条件を満たすメッセージが届きませんでした")

    def close(self):
        try:
            self.resp.close()
        finally:
            self.conn.close()


def read_jsonl(path):
    """JSONL のファイルを辞書の列として読む。"""
    import json as _json
    with open(path, encoding="utf-8") as f:
        return [_json.loads(line) for line in f if line.strip()]


def is_saved_entry(msg):
    """配信のメッセージが「保存しました/保存できませんでした」の system 記録(試合の最後の記録)なら True。"""
    if msg["event"] != "log":
        return False
    data = msg["data"]
    return data["kind"] == "system" and data["data"].get("type") in ("saved", "save_failed")


class Script:
    """決まった行動の列を順に返すボット(実行された行動の列だけで再実行するため)。"""

    def __init__(self, actions):
        self.actions = list(actions)

    def decide(self, obs):
        return self.actions.pop(0)
