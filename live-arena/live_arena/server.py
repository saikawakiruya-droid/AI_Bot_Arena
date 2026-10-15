"""観戦・操作の Web サーバー(LiveServer): 静的ページ・REST・SSE。

- 待ち受けは 127.0.0.1 だけ(11.1)。host に 127.0.0.1 / localhost 以外を渡すと ValueError。
- 要求の検証: Host ヘッダが `127.0.0.1:<port>` か `localhost:<port>` でなければ 403(DNS リバインディング対策)。
  POST は `Content-Type: application/json` かつ 64KB 以下の JSON オブジェクトだけ(それ以外は 400)。
  CORS ヘッダは返さない。
- 読み取り: GET / (画面)、/api/options(選択肢)、/api/state(Snapshot)、/api/stream(SSE)、
  /api/menu?player=N(play-console と同じ操作一覧とヘルプ)。
- 試合の状態を変えるのは MatchRunner(試合スレッド)だけ。サーバーは入出力の変換だけを行う。
- エラー応答は `{"ok": false, "error": "日本語の理由"}`。
"""
import dataclasses
import json
import os
import pathlib
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from play_console.commands import build_menu
from play_console.messages import help_text

from .broker import SseBroker
from .clock import RealClock
from .games import list_options
from .runner import MatchRunner

LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
MAX_BODY_BYTES = 64 * 1024
STATIC_DIR = pathlib.Path(__file__).resolve().parent / "static"
_DISCARD_LIMIT = 1024 * 1024          # 大きすぎる本文を読み捨てる上限(これを超えたら読まずに閉じる)


class HttpError(Exception):
    """HTTP のエラー応答(status と日本語の理由)。"""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def parse_player(value):
    """陣営の番号(0 か 1)。それ以外は 400。"""
    if isinstance(value, str) and value.strip() in ("0", "1"):
        return int(value)
    if isinstance(value, int) and not isinstance(value, bool) and value in (0, 1):
        return value
    raise HttpError(400, "陣営は 0(先手)か 1(後手)で指定してください")


def menu_items(game, obs, cat):
    """play-console の操作一覧を JSON にできる形にする。"""
    return [dict(dataclasses.asdict(i), args=list(i.args)) for i in build_menu(game, obs, cat)]


class _HttpServer(ThreadingHTTPServer):
    daemon_threads = True
    # Windows の SO_REUSEADDR は使用中のポートにも bind できてしまうため使わない(11.4)
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class LiveServer:
    """HTTP サーバー本体。runner と broker は呼び出し側が作って渡す(create_server を参照)。"""

    def __init__(self, runner, broker, host="127.0.0.1", port=0, static_dir=STATIC_DIR):
        if host not in LOOPBACK_HOSTS:
            raise ValueError(f"待ち受けアドレス「{host}」は使えません。このPCの中だけ(127.0.0.1 / localhost)で待ち受けます")
        self.runner = runner
        self.broker = broker
        self.static_dir = pathlib.Path(static_dir)
        self.httpd = _HttpServer(("127.0.0.1", port), _Handler)
        self.httpd.live = self
        self._thread = None
        self._closed = False
        self._lock = threading.Lock()

    @property
    def address(self):
        return self.httpd.server_address[:2]

    @property
    def port(self):
        return self.httpd.server_address[1]

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/"

    def allowed_hosts(self):
        return {f"{h}:{self.port}" for h in LOOPBACK_HOSTS}

    def start(self):
        """別スレッドで受け付けを始める(試合スレッドも起動する)。"""
        self.runner.start()
        if self._thread is None:
            self._thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05},
                                            name="live-server", daemon=True)
            self._thread.start()

    def serve_forever(self):
        """このスレッドで受け付ける(Ctrl+C などで抜けるまで)。"""
        self.runner.start()
        self.httpd.serve_forever(poll_interval=0.2)

    def close(self):
        """配信の接続を閉じ、受け付けを止め、試合スレッドを止める。何度呼んでもよい。"""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self.broker.close()               # SSE の送信ループを終わらせる
        if self._thread is not None:
            self.httpd.shutdown()
            self._thread.join(timeout=5.0)
            self._thread = None
        self.httpd.server_close()
        self.runner.close()

    # ---- 窓口(ハンドラのスレッドから) ----

    def get(self, path, query):
        if path in ("/", "/index.html"):
            return "page", None
        if path == "/api/options":
            return 200, list_options()
        if path == "/api/state":
            return 200, self.runner.snapshot()
        if path == "/api/menu":
            return 200, self._menu(query)
        raise HttpError(404, f"「{path}」は見つかりません")

    def post(self, path, body):
        raise HttpError(404, f"「{path}」は見つかりません")

    def _menu(self, query):
        player = parse_player((query.get("player") or [None])[0])
        snap = self.runner.snapshot()
        if snap.get("match_id") is None or not snap.get("observations"):
            raise HttpError(404, "試合がありません。先に試合を開始してください")
        game, obs, cat = snap["game"], snap["observations"][player], snap["catalog"]
        return {"ok": True, "items": menu_items(game, obs, cat), "help": help_text(game, cat, obs)}


class _Handler(BaseHTTPRequestHandler):
    server_version = "LiveArena"
    sys_version = ""

    @property
    def live(self):
        return self.server.live

    def log_message(self, format, *args):   # 要求ごとの記録は出さない
        pass

    # ---- 応答 ----

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status, data):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _send_error(self, status, message):
        self._send_json(status, {"ok": False, "error": message})

    def _check_host(self):
        if self.headers.get("Host", "") not in self.live.allowed_hosts():
            raise HttpError(403, "Host ヘッダが正しくありません。表示されたアドレス(http://127.0.0.1:<port>/)で開いてください")

    def _handle(self, fn):
        try:
            self._check_host()
            fn()
        except HttpError as e:
            self._send_error(e.status, e.message)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:  # サーバーは落とさない
            try:
                self._send_error(500, f"サーバーの内部エラー: {type(e).__name__}: {e}")
            except OSError:
                pass

    # ---- メソッド ----

    def do_GET(self):
        self._handle(self._get)

    def do_POST(self):
        self._handle(self._post)

    def do_OPTIONS(self):
        self._handle(lambda: self._send_error(405, "この操作(OPTIONS)は使えません"))

    def do_PUT(self):
        self._handle(lambda: self._send_error(405, "この操作(PUT)は使えません"))

    do_DELETE = do_PATCH = do_PUT

    def _get(self):
        parts = urlsplit(self.path)
        if parts.path == "/api/stream":
            self._stream()
            return
        status, data = self.live.get(parts.path, parse_qs(parts.query))
        if status == "page":
            self._send(200, (self.live.static_dir / "index.html").read_bytes(), "text/html; charset=utf-8")
        else:
            self._send_json(status, data)

    def _post(self):
        body = self._read_json()
        status, data = self.live.post(urlsplit(self.path).path, body)
        self._send_json(status, data)

    def _read_json(self):
        ctype = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = None
        if length is not None and length > MAX_BODY_BYTES:
            if length <= _DISCARD_LIMIT:
                self.rfile.read(length)       # 読み捨ててから応答する(接続のリセットを避ける)
            else:
                self.close_connection = True
            raise HttpError(400, f"本文が大きすぎます({MAX_BODY_BYTES // 1024}KB まで)")
        if ctype != "application/json":
            if length:
                self.rfile.read(length)
            raise HttpError(400, "本文は JSON(Content-Type: application/json)で送ってください")
        if length is None:
            raise HttpError(400, "本文の長さ(Content-Length)を指定してください")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise HttpError(400, "本文が JSON として読めません") from None
        if not isinstance(data, dict):
            raise HttpError(400, "本文は JSON のオブジェクト({...})で送ってください")
        return data

    def _stream(self):
        client = self.live.broker.connect(self.headers.get("Last-Event-ID"))
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.flush()

            def write(data):
                self.wfile.write(data)
                self.wfile.flush()

            client.serve(write)
        finally:
            client.close()


def create_server(out_dir, port=0, host="127.0.0.1", clock=None, make_agents=None, now_label=None):
    """配信の中継・試合スレッド・サーバーを組み立てる(まだ受け付けは始めない)。"""
    if host not in LOOPBACK_HOSTS:
        raise ValueError(f"待ち受けアドレス「{host}」は使えません。このPCの中だけ(127.0.0.1 / localhost)で待ち受けます")
    broker = SseBroker()
    runner = MatchRunner(clock or RealClock(), broker.attach, broker.publish_state, pathlib.Path(out_dir),
                         make_agents=make_agents, now_label=now_label)
    try:
        return LiveServer(runner, broker, host=host, port=port)
    except BaseException:
        broker.close()
        raise
