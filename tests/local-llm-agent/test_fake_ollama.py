"""1.2: 偽の Ollama サーバー。"""
import http.client
import json
import socket
import time
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fake_ollama import FakeOllama, reply


def call(server, method, path, body=None, timeout=5.0):
    """(status, 本文の bytes) を返す。"""
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=timeout)
    try:
        data = None if body is None else json.dumps(body).encode("utf-8")
        conn.request(method, path, body=data, headers={"Content-Type": "application/json"} if data else {})
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def chat(server, body=None, timeout=5.0):
    return call(server, "POST", "/api/chat", body or {"model": "m", "messages": [], "stream": False}, timeout)


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.server = FakeOllama().start()
        self.addCleanup(self.server.stop)

    def test_replies_follow_script_order(self):
        self.server.push(reply("一つ目"), reply("二つ目", thinking="考え中"))
        s1, b1 = chat(self.server)
        s2, b2 = chat(self.server)
        self.assertEqual((s1, s2), (200, 200))
        d1, d2 = json.loads(b1), json.loads(b2)
        self.assertEqual(d1["message"]["content"], "一つ目")
        self.assertEqual(d1["message"]["role"], "assistant")
        self.assertNotIn("thinking", d1["message"])
        self.assertEqual(d2["message"]["content"], "二つ目")
        self.assertEqual(d2["message"]["thinking"], "考え中")
        self.assertTrue(d1["done"])

    def test_metrics_are_given_in_ollama_units(self):
        self.server.push(reply("x", prompt_tokens=120, eval_tokens=30, prompt_eval_ms=40, eval_ms=300, load_ms=5,
                               done_reason="length"))
        d = json.loads(chat(self.server)[1])
        self.assertEqual(d["prompt_eval_count"], 120)
        self.assertEqual(d["eval_count"], 30)
        self.assertEqual(d["prompt_eval_duration"], 40_000_000)
        self.assertEqual(d["eval_duration"], 300_000_000)
        self.assertEqual(d["load_duration"], 5_000_000)
        self.assertEqual(d["done_reason"], "length")

    def test_metrics_can_be_omitted_or_overridden(self):
        self.server.push(reply("x", metrics=False), reply("y", extra={"eval_count": "many"}))
        d1 = json.loads(chat(self.server)[1])
        for k in ("prompt_eval_count", "eval_count", "prompt_eval_duration", "eval_duration", "load_duration"):
            self.assertNotIn(k, d1)
        self.assertEqual(json.loads(chat(self.server)[1])["eval_count"], "many")

    def test_status_code_and_error_text(self):
        self.server.push(reply(status=404, error="model 'm' not found"), reply(status=500, error="boom"))
        s1, b1 = chat(self.server)
        s2, b2 = chat(self.server)
        self.assertEqual(s1, 404)
        self.assertEqual(json.loads(b1), {"error": "model 'm' not found"})
        self.assertEqual(s2, 500)
        self.assertEqual(json.loads(b2), {"error": "boom"})

    def test_raw_body_is_sent_as_is(self):
        self.server.push(reply(raw=b"{not json"))
        self.assertEqual(chat(self.server), (200, b"{not json"))

    def test_huge_body(self):
        self.server.push(reply(huge=2_000_000))
        status, body = chat(self.server)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body), 2_000_000)
        self.assertIsInstance(json.loads(body)["message"]["content"], str)

    def test_delay_is_reproduced(self):
        self.server.push(reply("late", delay=0.3))
        t0 = time.monotonic()
        status, _ = chat(self.server)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(time.monotonic() - t0, 0.25)

    def test_delay_causes_client_timeout(self):
        self.server.push(reply("late", delay=1.0))
        with self.assertRaises((TimeoutError, socket.timeout)):
            chat(self.server, timeout=0.2)

    def test_disconnect_closes_without_response(self):
        self.server.push(reply(disconnect=True))
        with self.assertRaises((http.client.RemoteDisconnected, ConnectionError, http.client.BadStatusLine)):
            chat(self.server)

    def test_default_reply_when_script_is_empty(self):
        s, b = chat(self.server)
        self.assertEqual(s, 500)
        self.assertIn("error", json.loads(b))
        server = FakeOllama(default=reply("いつも")).start()
        self.addCleanup(server.stop)
        for _ in range(3):
            self.assertEqual(json.loads(chat(server)[1])["message"]["content"], "いつも")

    def test_script_given_at_construction(self):
        server = FakeOllama(script=[reply("a"), reply("b")]).start()
        self.addCleanup(server.stop)
        self.assertEqual([json.loads(chat(server)[1])["message"]["content"] for _ in range(2)], ["a", "b"])
        self.assertEqual(server.pending(), 0)


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.server = FakeOllama(default=reply("ok")).start()
        self.addCleanup(self.server.stop)

    def test_request_bodies_are_recorded(self):
        body = {"model": "qwen3:4b", "messages": [{"role": "user", "content": "こんにちは"}], "stream": False,
                "think": False, "options": {"temperature": 0.2}}
        chat(self.server, body)
        chat(self.server, {"model": "other", "messages": []})
        self.assertEqual(self.server.chat_bodies(), [body, {"model": "other", "messages": []}])
        rec = self.server.requests[0]
        self.assertEqual((rec["method"], rec["path"]), ("POST", "/api/chat"))

    def test_non_json_request_body_is_recorded_raw(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        conn.request("POST", "/api/chat", body=b"plain")
        conn.getresponse().read()
        conn.close()
        self.assertIsNone(self.server.requests[-1]["body"])
        self.assertEqual(self.server.requests[-1]["raw"], b"plain")


class InfoTests(unittest.TestCase):
    def test_models_and_version(self):
        server = FakeOllama(models=["qwen3:4b", "gemma3:4b"], version="0.35.1").start()
        self.addCleanup(server.stop)
        s, b = call(server, "GET", "/api/tags")
        self.assertEqual(s, 200)
        self.assertEqual([m["name"] for m in json.loads(b)["models"]], ["qwen3:4b", "gemma3:4b"])
        s, b = call(server, "GET", "/api/version")
        self.assertEqual((s, json.loads(b)), (200, {"version": "0.35.1"}))
        self.assertEqual([r["path"] for r in server.requests], ["/api/tags", "/api/version"])
        self.assertEqual(server.chat_bodies(), [])

    def test_unknown_path_is_404(self):
        server = FakeOllama().start()
        self.addCleanup(server.stop)
        self.assertEqual(call(server, "GET", "/nope")[0], 404)

    def test_base_url_is_loopback(self):
        with FakeOllama() as server:
            self.assertEqual(server.base_url, f"http://127.0.0.1:{server.port}")


class StopTests(unittest.TestCase):
    def test_port_is_released_after_stop(self):
        server = FakeOllama().start()
        port = server.port
        server.stop()
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))        # 解放されていれば同じポートに結び付けられる
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()

    def test_stop_does_not_wait_for_long_delay(self):
        server = FakeOllama(default=reply("x", delay=30)).start()
        try:
            chat(server, timeout=0.1)
        except (TimeoutError, socket.timeout):
            pass
        t0 = time.monotonic()
        server.stop()
        self.assertLess(time.monotonic() - t0, 3.0)

    def test_stop_twice_is_safe(self):
        server = FakeOllama().start()
        server.stop()
        server.stop()


if __name__ == "__main__":
    unittest.main()
