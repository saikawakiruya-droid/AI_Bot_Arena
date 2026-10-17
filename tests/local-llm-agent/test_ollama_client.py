"""2.4: Ollama への接続(OllamaClient)。偽の Ollama サーバーだけを使う。"""
import json
import socket
import time
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fake_ollama import FakeOllama, reply
from llm_agent.ollama_client import MAX_RESPONSE_BYTES, ChatResult, OllamaClient, OllamaError

SCHEMA = {"type": "object", "properties": {"action": {"type": "string"}}, "required": ["action"]}
MESSAGES = [{"role": "system", "content": "あなたはボット"}, {"role": "user", "content": "観測"}]
OPTIONS = {"temperature": 0.2, "num_predict": 256, "num_ctx": 8192}


def free_port():
    """待ち受けのいない loopback のポート番号。"""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ClientTestCase(unittest.TestCase):
    def setUp(self):
        self.server = FakeOllama(models=("qwen3:4b", "gemma3:1b"), version="0.35.1").start()
        self.addCleanup(self.server.stop)
        self.client = OllamaClient(self.server.base_url)

    def chat(self, think=False, timeout_s=5.0, model="qwen3:4b"):
        return self.client.chat(model, MESSAGES, SCHEMA, think=think, options=dict(OPTIONS),
                                keep_alive="10m", timeout_s=timeout_s)

    def assert_error(self, kind, **kw):
        with self.assertRaises(OllamaError) as cm:
            self.chat(**kw)
        self.assertEqual(cm.exception.kind, kind)
        return cm.exception


class RequestBodyTests(ClientTestCase):
    def test_body(self):
        self.server.push(reply('{"action": "wait"}'))
        self.chat(think=False)
        body = self.server.chat_bodies()[0]
        self.assertEqual(body["model"], "qwen3:4b")
        self.assertEqual(body["messages"], MESSAGES)
        self.assertIs(body["stream"], False)
        self.assertEqual(body["format"], SCHEMA)
        self.assertEqual(body["options"], OPTIONS)
        self.assertEqual(body["keep_alive"], "10m")
        self.assertIs(body["think"], False)

    def test_think_three_ways(self):
        self.server.push(reply("{}"), reply("{}"), reply("{}"))
        self.chat(think=True)
        self.chat(think=False)
        self.chat(think=None)
        b_true, b_false, b_none = self.server.chat_bodies()
        self.assertIs(b_true["think"], True)
        self.assertIs(b_false["think"], False)
        self.assertNotIn("think", b_none)

    def test_path_and_method(self):
        self.server.push(reply("{}"))
        self.chat()
        req = self.server.requests[-1]
        self.assertEqual((req["method"], req["path"]), ("POST", "/api/chat"))


class ResultTests(ClientTestCase):
    def test_metrics_copied(self):
        self.server.push(reply('{"action": "wait"}', prompt_tokens=123, eval_tokens=45, prompt_eval_ms=12.5,
                               eval_ms=300.0, load_ms=7.0, done_reason="stop"))
        r = self.chat()
        self.assertIsInstance(r, ChatResult)
        self.assertEqual(r.content, '{"action": "wait"}')
        self.assertEqual(r.prompt_tokens, 123)
        self.assertEqual(r.eval_tokens, 45)
        self.assertAlmostEqual(r.prompt_eval_ms, 12.5)
        self.assertAlmostEqual(r.eval_ms, 300.0)
        self.assertAlmostEqual(r.load_ms, 7.0)
        self.assertEqual(r.done_reason, "stop")
        self.assertEqual(r.thinking_chars, 0)
        self.assertIsInstance(r.wall_ms, int)
        self.assertGreaterEqual(r.wall_ms, 0)

    def test_wall_ms_measures_delay(self):
        self.server.push(reply("{}", delay=0.2))
        r = self.chat()
        self.assertGreaterEqual(r.wall_ms, 150)

    def test_missing_metrics_are_none(self):
        self.server.push(reply("{}", metrics=False, done_reason=None))
        r = self.chat()
        self.assertEqual(r.content, "{}")
        for name in ("prompt_tokens", "eval_tokens", "prompt_eval_ms", "eval_ms", "load_ms", "done_reason"):
            self.assertIsNone(getattr(r, name), name)

    def test_wrong_type_metrics_are_none(self):
        self.server.push(reply("{}", extra={"prompt_eval_count": "100", "eval_count": True,
                                            "prompt_eval_duration": None, "eval_duration": [1],
                                            "load_duration": "5", "done_reason": 3}))
        r = self.chat()
        for name in ("prompt_tokens", "eval_tokens", "prompt_eval_ms", "eval_ms", "load_ms", "done_reason"):
            self.assertIsNone(getattr(r, name), name)

    def test_thinking_chars(self):
        self.server.push(reply("{}", thinking="考えています。"), reply("{}", extra={"message": {
            "role": "assistant", "content": "{}", "thinking": 5}}))
        self.assertEqual(self.chat(think=True).thinking_chars, 7)
        self.assertEqual(self.chat(think=True).thinking_chars, 0)  # 文字列でない思考は 0

    def test_thinking_not_in_content(self):
        self.server.push(reply('{"action": "wait"}', thinking='{"action": "spawn"}'))
        self.assertEqual(self.chat(think=True).content, '{"action": "wait"}')


class ErrorTests(ClientTestCase):
    def test_404_is_model_not_found(self):
        self.server.push(reply(status=404, error="model 'nope' not found"))
        e = self.assert_error("model_not_found", model="nope")
        self.assertEqual(e.status, 404)
        self.assertIn("nope", e.detail)
        self.assertIn("nope", str(e))
        self.assertIn("ollama pull nope", str(e))

    def test_other_status_is_server_error(self):
        for status in (400, 500, 503):
            with self.subTest(status=status):
                self.server.push(reply(status=status, error="think value not supported"))
                e = self.assert_error("server_error")
                self.assertEqual(e.status, status)
                self.assertEqual(e.detail, "think value not supported")
                self.assertIn(str(status), str(e))

    def test_detail_is_truncated(self):
        self.server.push(reply(status=500, error="x" * 1000))
        e = self.assert_error("server_error")
        self.assertLessEqual(len(e.detail), 200)

    def test_delay_is_timeout(self):
        self.server.push(reply("{}", delay=3.0))
        start = time.monotonic()
        e = self.assert_error("timeout", timeout_s=0.3)
        self.assertLess(time.monotonic() - start, 2.5)
        self.assertIn("0.3", str(e))

    def test_connection_refused_is_unavailable(self):
        client = OllamaClient(f"http://127.0.0.1:{free_port()}")
        with self.assertRaises(OllamaError) as cm:
            client.chat("m", MESSAGES, SCHEMA, think=False, options=OPTIONS, keep_alive="10m", timeout_s=10.0)
        self.assertEqual(cm.exception.kind, "unavailable")
        self.assertIn("ollama serve", str(cm.exception))

    def test_disconnect_is_unavailable(self):
        self.server.push(reply(disconnect=True))
        self.assert_error("unavailable")

    def test_bad_responses(self):
        cases = {
            "壊れた JSON": reply(raw=b"{not json"),
            "オブジェクトでない": reply(raw=b"[1, 2]"),
            "message が無い": reply(raw=b'{"done": true}'),
            "content が文字列でない": reply(extra={"message": {"role": "assistant", "content": {"action": "wait"}}}),
            "UTF-8 でない": reply(raw=b'{"message": {"content": "\xff"}}'),
        }
        for name, step in cases.items():
            with self.subTest(name):
                self.server.push(step)
                self.assert_error("bad_response")

    def test_oversized_body_is_bad_response(self):
        self.server.push(reply("{}", huge=MAX_RESPONSE_BYTES + 10))
        e = self.assert_error("bad_response")
        self.assertIn(str(MAX_RESPONSE_BYTES), str(e))

    def test_large_body_under_limit_is_ok(self):
        self.server.push(reply("", huge=MAX_RESPONSE_BYTES // 2))
        self.assertEqual(len(self.chat().content), MAX_RESPONSE_BYTES // 2)

    def test_error_is_runtime_error(self):
        self.assertTrue(issubclass(OllamaError, RuntimeError))


class LocalOnlyTests(unittest.TestCase):
    def test_non_local_rejected_before_connecting(self):
        for url in ("http://example.com:11434", "http://10.0.0.5:11434", "https://127.0.0.1:11434",
                    "file:///etc/passwd", ""):
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as cm:
                    OllamaClient(url)
                self.assertIn("127.0.0.1", str(cm.exception))

    def test_local_accepted(self):
        OllamaClient("http://localhost:11434")
        OllamaClient()  # 既定の接続先


class ReadyTests(ClientTestCase):
    def test_version_and_models(self):
        self.assertEqual(self.client.version(), "0.35.1")
        self.assertEqual(self.client.list_models(), ["qwen3:4b", "gemma3:1b"])

    def test_ensure_ready_ok(self):
        self.assertEqual(self.client.ensure_ready(["qwen3:4b", "gemma3:1b"]), "0.35.1")
        self.assertEqual(self.server.chat_bodies(), [])  # 問い合わせ(生成)はしない

    def test_ensure_ready_no_server(self):
        url = f"http://127.0.0.1:{free_port()}"
        with self.assertRaises(OllamaError) as cm:
            OllamaClient(url).ensure_ready(["qwen3:4b"])
        e = cm.exception
        self.assertEqual(e.kind, "unavailable")
        self.assertIn(url, str(e))
        self.assertIn("ollama serve", str(e))

    def test_ensure_ready_missing_model(self):
        with self.assertRaises(OllamaError) as cm:
            self.client.ensure_ready(["qwen3:4b", "qwen3.5:9b"])
        e = cm.exception
        msg = str(e)
        self.assertEqual(e.kind, "model_not_found")
        self.assertIn("qwen3.5:9b", msg)
        self.assertIn("qwen3:4b", msg)       # サーバーにあるモデルの一覧
        self.assertIn("gemma3:1b", msg)
        self.assertIn("ollama pull qwen3.5:9b", msg)

    def test_ensure_ready_missing_model_empty_server(self):
        self.server.models = []
        with self.assertRaises(OllamaError) as cm:
            self.client.ensure_ready(["qwen3:4b"])
        self.assertEqual(cm.exception.kind, "model_not_found")
        self.assertIn("ollama pull qwen3:4b", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class RawServer:
    """1回の接続ごとに handler(conn) を呼ぶ最小のサーバー(転送・少しずつ送る応答の再現用)。"""

    def __init__(self, handler):
        import threading
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.handler = handler
        self.hits = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            with conn:
                try:
                    conn.settimeout(5)
                    self.hits.append(self._read_request(conn))
                    self.handler(conn, self._stop)
                except OSError:
                    pass

    @staticmethod
    def _read_request(conn):
        """要求を本文まで読み切る(読み残したまま閉じると相手に接続のリセットが届くため)。"""
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(65536)
            if not chunk:
                return data
            data += chunk
        head, _, body = data.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n")[1:]:
            name, _, value = line.partition(b":")
            if name.strip().lower() == b"content-length":
                length = int(value.strip())
        while len(body) < length:
            chunk = conn.recv(65536)
            if not chunk:
                break
            body += chunk
        return head + b"\r\n\r\n" + body

    def stop(self):
        self._stop.set()
        self._thread.join(2)
        self.sock.close()


def redirect_to(location):
    def handle(conn, stop):
        conn.sendall(("HTTP/1.1 302 Found\r\nLocation: " + location +
                      "\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").encode("ascii"))
    return handle


def trickle(total_s, pieces):
    body = json.dumps({"message": {"content": '{"action": "wait"}'}, "done_reason": "stop"}).encode("utf-8")
    def handle(conn, stop):
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                     + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n")
        step = max(1, len(body) // pieces)
        for i in range(0, len(body), step):
            if stop.wait(total_s / pieces):
                return
            conn.sendall(body[i:i + step])
    return handle


class RedirectTests(unittest.TestCase):
    def start(self, handler):
        server = RawServer(handler)
        self.addCleanup(server.stop)
        return server

    def chat(self, client, timeout_s=5.0):
        return client.chat("qwen3:4b", MESSAGES, SCHEMA, think=False, options=dict(OPTIONS),
                           keep_alive="10m", timeout_s=timeout_s)

    def test_redirect_is_refused_without_following(self):
        target = self.start(lambda conn, stop: None)
        for location in ("http://example.com/api/chat", f"{target.base_url}/api/chat"):
            with self.subTest(location=location):
                server = self.start(redirect_to(location))
                with self.assertRaises(OllamaError) as cm:
                    self.chat(OllamaClient(server.base_url))
                self.assertEqual(cm.exception.kind, "server_error")
                self.assertIn("転送", str(cm.exception))
                self.assertEqual(cm.exception.status, 302)
        self.assertEqual(target.hits, [])
        server = self.start(redirect_to("http://example.com/api/tags"))
        with self.assertRaises(OllamaError):
            OllamaClient(server.base_url).list_models()


class DeadlineTests(unittest.TestCase):
    def start(self, handler):
        server = RawServer(handler)
        self.addCleanup(server.stop)
        return server

    def chat(self, client, timeout_s=5.0):
        return client.chat("qwen3:4b", MESSAGES, SCHEMA, think=False, options=dict(OPTIONS),
                           keep_alive="10m", timeout_s=timeout_s)

    def test_slow_trickle_exceeds_overall_deadline(self):
        # 1回ごとの待ちは 0.15 秒(期限 0.6 秒より短い)だが、全体では約 3 秒かかる
        server = self.start(trickle(3.0, 20))
        start = time.monotonic()
        with self.assertRaises(OllamaError) as cm:
            self.chat(OllamaClient(server.base_url), timeout_s=0.6)
        self.assertEqual(cm.exception.kind, "timeout")
        self.assertLess(time.monotonic() - start, 1.5)

    def test_trickle_within_deadline_is_ok(self):
        server = self.start(trickle(0.3, 5))
        result = self.chat(OllamaClient(server.base_url), timeout_s=3.0)
        self.assertEqual(result.content, '{"action": "wait"}')
