"""HTTP `/decide` の約束(参照クライアント arena_interface.http_client)。

テスト内で loopback(127.0.0.1)・ポート0の標準ライブラリのサーバーを起動する。外部ネットワークには接続しない。
"""
import http.server
import inspect
import json
import pathlib
import sys
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import validate as v  # noqa: E402
from arena_interface.http_client import MAX_BODY, AgentHttpError, HttpBot  # noqa: E402

OBS = json.loads((ROOT / "arena-interface" / "samples" / "observation_battlecats.json").read_text(encoding="utf-8"))


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        srv = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        srv.requests.append({"path": self.path, "content_type": self.headers.get("Content-Type"),
                             "body": json.loads(body)})
        status, payload = srv.reply
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class HttpClientTests(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.server.requests, self.server.reply = [], (200, b"{}")
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/decide"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)

    def test_post_decide_roundtrip(self):
        action = {"action": "spawn", "unit": "archer"}
        self.server.reply = (200, json.dumps(action).encode("utf-8"))
        got = HttpBot(self.url).decide(OBS)
        self.assertEqual(got, action)
        self.assertEqual(v.validate_action(got), [])  # 応答の検証には行動の検証を使える
        self.assertEqual(len(self.server.requests), 1)
        req = self.server.requests[0]
        self.assertEqual(req["path"], "/decide")
        self.assertEqual(req["content_type"], "application/json")
        self.assertEqual(req["body"], OBS)

    def test_http_error_has_status(self):
        for code in (500, 404):
            self.server.reply = (code, b'{"error": "x"}')
            with self.assertRaises(AgentHttpError) as cm:
                HttpBot(self.url).decide(OBS)
            self.assertEqual(cm.exception.code, code)

    def test_body_read_up_to_max(self):
        self.assertEqual(MAX_BODY, 65536)
        big = json.dumps({"action": "wait", "pad": "x" * MAX_BODY}).encode("utf-8")
        self.server.reply = (200, big)
        with self.assertRaises(ValueError):  # 上限までしか読まないので JSON として壊れる
            HttpBot(self.url).decide(OBS)


class HttpClientConfigTests(unittest.TestCase):
    def test_non_loopback_rejected_before_connect(self):
        for url in ("http://192.0.2.1:9/decide", "http://example.invalid/decide", "http://10.0.0.1/decide"):
            with self.assertRaises(ValueError):
                HttpBot(url)

    def test_loopback_names_allowed(self):
        for url in ("http://127.0.0.1:1/decide", "http://localhost:1/decide"):
            self.assertEqual(HttpBot(url).url, url)  # 作るだけ。接続しない

    def test_remote_allowed_explicitly(self):
        bot = HttpBot("http://192.0.2.1:9/decide", allow_remote=True)  # 作るだけ。接続しない
        self.assertEqual(bot.url, "http://192.0.2.1:9/decide")

    def test_default_timeout(self):
        self.assertEqual(inspect.signature(HttpBot).parameters["timeout"].default, 2.0)
        self.assertEqual(HttpBot("http://127.0.0.1:1/decide").timeout, 2.0)


if __name__ == "__main__":
    unittest.main()
