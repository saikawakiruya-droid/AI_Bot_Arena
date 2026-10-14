"""ダミーエージェントのHTTPサーバー(POST /decide)。loopback 専用。"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from arena_interface.http_client import MAX_BODY
from arena_interface.validate import validate_observation


def serve(agent, game="battlecats", host="127.0.0.1", port=0):
    """HTTPサーバーをスレッドで起動し、(server, url) を返す。停止は server.shutdown()。

    観測が契約に適合しなければ 400。agent が例外を送出すれば 500(TimeoutError は応答せず接続を閉じる)。
    """
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("loopback only")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # テスト出力を汚さない
            pass

        def _send(self, code, obj=None):
            body = json.dumps(obj).encode() if obj is not None else b""
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/decide":
                return self._send(404)
            n = int(self.headers.get("Content-Length", "0"))
            if n > MAX_BODY:
                return self._send(413)
            try:
                obs = json.loads(self.rfile.read(n))
            except ValueError:
                return self._send(400, {"error": "bad json"})
            errs = validate_observation(obs, game)
            if errs:
                return self._send(400, {"error": errs})
            try:
                action = agent.decide(obs)
            except TimeoutError:
                return  # 応答せず接続を閉じる → クライアント側で通信エラー(例外)になる
            except Exception as e:
                return self._send(500, {"error": str(e)})
            self._send(200, action)

    class Server(HTTPServer):
        def handle_error(self, request, client_address):
            # クライアントがタイムアウトで切断した後の書き込み失敗は想定内なので黙る
            if isinstance(sys.exc_info()[1], (ConnectionError, OSError)):
                return
            super().handle_error(request, client_address)

    server = Server((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://{host}:{server.server_address[1]}/decide"
