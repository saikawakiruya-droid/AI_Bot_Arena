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

from arena_interface.validate import validate_action
from play_console.commands import ArgRequest, Meta, ParseError, build_menu, parse_line
from play_console.messages import help_text

from .broker import SseBroker
from .clock import RealClock
from .games import list_options
from .decisions import APPROVAL_CHOICES
from .runner import Command, MatchRunner

LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
MAX_BODY_BYTES = 64 * 1024
STATIC_DIR = pathlib.Path(__file__).resolve().parent / "static"
_DISCARD_LIMIT = 1024 * 1024          # 大きすぎる本文を読み捨てる上限(これを超えたら読まずに閉じる)
_SIMPLE_CONTROLS = ("pause", "resume", "step", "next_decision", "end")
_CONTROLS = _SIMPLE_CONTROLS + ("speed", "mode")


class HttpError(Exception):
    """HTTP のエラー応答(status と日本語の理由)。"""

    def __init__(self, status, message, extra=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra or {}


class _HelpReply(HttpError):
    """コマンド行の help: 予約はせず、play-console と同じヘルプを返す(400、error と help に同じ文)。"""

    def __init__(self, text):
        super().__init__(400, text, {"help": text})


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
        handler = _POST_ROUTES.get(path)
        if handler is None:
            raise HttpError(404, f"「{path}」は見つかりません")
        return handler(self, body)

    def _submit(self, name, args=None, reply=None):
        """試合スレッドへ命令し、結果を HTTP の応答(200 か日本語の理由つきのエラー)にする。"""
        result = self.runner.submit(Command(name, dict(args or {})))
        if not result.ok:
            raise HttpError(result.status or 500, result.error or "操作に失敗しました")
        out = {"ok": True}
        out.update(result.data or {})
        out.update(reply or {})
        return 200, out

    def _post_match(self, body):
        return self._submit("start", {"config": body})

    def _post_control(self, body):
        command = body.get("command")
        if command in _SIMPLE_CONTROLS:
            return self._submit(command)
        if command == "speed":
            return self._submit("speed", {"speed": body.get("speed")})
        if command == "mode":
            return self._submit("mode", {"mode": body.get("mode")})
        raise HttpError(400, f"進行の操作「{command}」はありません。選べる値: {', '.join(_CONTROLS)}")

    def _post_operator(self, body):
        player = parse_player(body.get("player"))
        return self._submit("operator", {"player": player, "operator": body.get("operator")})

    def _post_reserve(self, body):
        player = parse_player(body.get("player"))
        action = self._parse_line(player, body.get("line"))
        return self._submit("reserve", {"player": player, "action": action}, reply={"action": action})

    def _post_cancel(self, body):
        return self._submit("cancel_reservation", {"player": parse_player(body.get("player"))})

    def _post_approval(self, body):
        player = parse_player(body.get("player"))
        choice = body.get("choice")
        if choice not in APPROVAL_CHOICES:
            raise HttpError(400, f"承認の選択「{choice}」はありません。選べる値: {', '.join(APPROVAL_CHOICES)}")
        action = self._parse_line(player, body.get("line")) if choice == "replace" else None
        return self._submit("approval", {"player": player, "choice": choice, "action": action})

    def _post_note(self, body):
        player = parse_player(body.get("player"))
        text = body.get("text")
        if text is not None and not isinstance(text, str):
            raise HttpError(400, "指示メモは文字列で指定してください")
        return self._submit("note", {"player": player, "text": text or ""})

    def _parse_line(self, player, line):
        """コマンド行を play-console と同じ規則で行動にする。解釈できなければ日本語の理由で 400。"""
        if not isinstance(line, str):
            raise HttpError(400, "コマンド(line)を文字列で指定してください")
        snap = self.runner.snapshot()
        if snap.get("match_id") is None or not snap.get("observations"):
            raise HttpError(409, "試合がありません。先に試合を開始してください")
        game, obs, cat = snap["game"], snap["observations"][player], snap["catalog"]
        try:
            parsed = parse_line(game, line, build_menu(game, obs, cat), obs, cat)
        except ParseError as e:
            raise HttpError(400, str(e)) from None
        if isinstance(parsed, ArgRequest):
            raise HttpError(400, f"引数が足りません。続けて入力してください: {parsed.prompt}")
        if parsed is Meta.HELP:
            raise _HelpReply(help_text(game, cat, obs))
        if isinstance(parsed, Meta):
            raise HttpError(400, f"「{line.strip()}」はこの画面では使えません(状態は画面に表示されています)")
        errors = validate_action(parsed, game)   # 二重の防御(parse_line も検証済み)
        if errors:
            raise HttpError(400, "行動の形式が正しくありません: " + "; ".join(errors))
        return parsed

    def _menu(self, query):
        player = parse_player((query.get("player") or [None])[0])
        snap = self.runner.snapshot()
        if snap.get("match_id") is None or not snap.get("observations"):
            raise HttpError(404, "試合がありません。先に試合を開始してください")
        game, obs, cat = snap["game"], snap["observations"][player], snap["catalog"]
        return {"ok": True, "items": menu_items(game, obs, cat), "help": help_text(game, cat, obs)}


_POST_ROUTES = {
    "/api/match": LiveServer._post_match,
    "/api/control": LiveServer._post_control,
    "/api/operator": LiveServer._post_operator,
    "/api/reserve": LiveServer._post_reserve,
    "/api/reserve/cancel": LiveServer._post_cancel,
    "/api/approval": LiveServer._post_approval,
    "/api/note": LiveServer._post_note,
}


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

    def _send_error(self, status, message, extra=None):
        self._send_json(status, dict({"ok": False, "error": message}, **(extra or {})))

    def _check_host(self):
        if self.headers.get("Host", "") not in self.live.allowed_hosts():
            raise HttpError(403, "Host ヘッダが正しくありません。表示されたアドレス(http://127.0.0.1:<port>/)で開いてください")

    def _handle(self, fn):
        try:
            self._check_host()
            fn()
        except HttpError as e:
            self._send_error(e.status, e.message, e.extra)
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
