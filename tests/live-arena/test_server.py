"""LiveServer の読み取りの窓口・配信(SSE)・安全の確認のテスト。

127.0.0.1 の空きポートで起動し(時計は FakeClock)、テストの終わりに必ず止める。
"""
import dataclasses
import socket
import unittest

import helpers
from helpers import ServerHarness
from live_arena import games
from live_arena.runner import Command
from live_arena.server import MAX_BODY_BYTES, LiveServer
from play_console.commands import build_menu
from play_console.messages import help_text


def match_doc(game="battlecats", operators=("human", "human"), speed="max", max_ticks=20):
    return {"game": game, "scenario": "basic", "seed": 1, "max_ticks": max_ticks, "speed": speed,
            "sides": [{"operator": operators[0]}, {"operator": operators[1]}]}


def submit(h, name, **args):
    """操作の窓口を使わずに試合スレッドへ直接命令する(読み取りの窓口のテスト用)。"""
    result = h.server.runner.submit(Command(name, args))
    assert result.ok, result.error
    return result


class ReadEndpointsTest(unittest.TestCase):
    def setUp(self):
        self.h = ServerHarness(self)

    def test_page(self):
        status, headers, body = self.h.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["content-type"].startswith("text/html"))
        self.assertIn("charset=utf-8", headers["content-type"])
        page = (helpers.LIVE_DIR / "live_arena" / "static" / "index.html").read_bytes()
        self.assertEqual(body, page)

    def test_damage_page(self):
        """追補2: /damage でダメージの専用ページ(静的ファイル)を返す。"""
        page = (helpers.LIVE_DIR / "live_arena" / "static" / "damage.html").read_bytes()
        for path in ("/damage", "/damage.html", "/damage?decision=t5p0"):
            with self.subTest(path=path):
                status, headers, body = self.h.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(headers["content-type"].startswith("text/html"))
                self.assertIn("charset=utf-8", headers["content-type"])
                self.assertEqual(body, page)

    def test_damage_page_checks_host(self):
        status, _, body = self.h.request("GET", "/damage", host="evil.example")
        self.assertEqual(status, 403)
        self.assertIn("Host", body.decode("utf-8"))

    def test_unknown_path_is_404_json(self):
        status, body = self.h.get_json("/api/nothing")
        self.assertEqual(status, 404)
        self.assertFalse(body["ok"])
        self.assertTrue(body["error"])

    def test_options(self):
        status, body = self.h.get_json("/api/options")
        self.assertEqual(status, 200)
        self.assertEqual(body, games.list_options())

    def test_state_idle(self):
        status, body = self.h.get_json("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(body["run_state"], "idle")
        self.assertIsNone(body["match_id"])

    def test_menu_without_match_is_404(self):
        status, body = self.h.get_json("/api/menu?player=0")
        self.assertEqual(status, 404)
        self.assertFalse(body["ok"])
        self.assertIn("試合", body["error"])

    def test_menu_same_as_play_console(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                if game == "clash":
                    submit(self.h, "end")
                submit(self.h, "start", config=match_doc(game))
                _, snap = self.h.get_json("/api/state")
                self.assertEqual(snap["game"], game)
                for p in (0, 1):
                    status, menu = self.h.get_json(f"/api/menu?player={p}")
                    self.assertEqual(status, 200, menu)
                    obs, cat = snap["observations"][p], snap["catalog"]
                    expected = [dict(dataclasses.asdict(i), args=list(i.args)) for i in build_menu(game, obs, cat)]
                    self.assertEqual(menu["items"], expected)
                    self.assertTrue(expected)
                    self.assertEqual(menu["help"], help_text(game, cat, obs))

    def test_menu_bad_player_is_400(self):
        submit(self.h, "start", config=match_doc())
        for q in ("player=2", "player=x", ""):
            status, body = self.h.get_json("/api/menu?" + q)
            self.assertEqual(status, 400, q)
            self.assertIn("陣営", body["error"])


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.h = ServerHarness(self)

    def open(self, last_event_id=None):
        s = self.h.open_stream(last_event_id)
        self.addCleanup(s.close)
        return s

    def test_stream_headers_and_messages(self):
        s = self.open()
        self.assertEqual(s.status, 200)
        self.assertTrue(s.headers["content-type"].startswith("text/event-stream"))
        self.assertEqual(s.headers.get("cache-control"), "no-store")
        self.assertNotIn("access-control-allow-origin", s.headers)
        submit(self.h, "start", config=match_doc())
        seen = s.until(lambda m: m["event"] == "log")
        reset = next(m for m in seen if m["event"] == "reset")
        self.assertEqual(reset["data"], {"match_id": 1})
        self.assertEqual(seen[-1]["id"], f"1:{seen[-1]['data']['seq']}")
        s.until(lambda m: m["event"] == "state" and m["data"].get("match_id") == 1)

    def test_resume_with_last_event_id(self):
        submit(self.h, "start", config=match_doc(operators=("agent", "agent")))
        submit(self.h, "step")
        snap = self.h.wait_state(lambda s: s["tick"] >= 1 and s["run_state"] == "paused")
        last = snap["last_seq"]
        self.assertGreaterEqual(last, 2)
        first = self.open()
        logs = [m for m in first.until(lambda m: m["event"] == "log" and m["data"]["seq"] == last)
                if m["event"] == "log"]
        self.assertEqual([m["data"]["seq"] for m in logs], list(range(1, last + 1)))
        first.close()
        again = self.open(last_event_id="1:1")
        m = again.until(lambda m: m["event"] == "log")
        self.assertEqual([x["event"] for x in m if x["event"] == "reset"], [])
        self.assertEqual(m[-1]["data"]["seq"], 2)
        other = self.open(last_event_id="9:1")
        m = other.until(lambda m: m["event"] == "log")
        self.assertIn("reset", [x["event"] for x in m])
        self.assertEqual(m[-1]["data"]["seq"], 1)


class SafetyTest(unittest.TestCase):
    def setUp(self):
        self.h = ServerHarness(self)

    def test_refuses_non_loopback_host(self):
        for host in ("0.0.0.0", "", "192.168.0.1", "::"):
            with self.subTest(host=host):
                with self.assertRaises(ValueError) as cm:
                    LiveServer(self.h.server.runner, self.h.server.broker, host=host, port=0)
                self.assertIn("127.0.0.1", str(cm.exception))

    def test_binds_loopback_only(self):
        self.assertEqual(self.h.server.address[0], "127.0.0.1")

    def test_wrong_host_header_is_403(self):
        for host in ("evil.example", f"evil.example:{self.h.port}", "127.0.0.1", f"127.0.0.1:{self.h.port + 1}", ""):
            with self.subTest(host=host):
                status, headers, body = self.h.request("GET", "/api/state", host=host)
                self.assertEqual(status, 403)
                self.assertIn("Host", body.decode("utf-8"))
        status, _, _ = self.h.request("POST", "/api/match", match_doc(), host="evil.example")
        self.assertEqual(status, 403)
        status, _, _ = self.h.request("GET", "/api/state", host=f"localhost:{self.h.port}")
        self.assertEqual(status, 200)

    def test_post_must_be_json(self):
        status, _, body = self.h.request("POST", "/api/match", "game=battlecats",
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 400)
        self.assertIn("application/json", body.decode("utf-8"))
        status, _, body = self.h.request("POST", "/api/match", "{not json", headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        self.assertIn("JSON", body.decode("utf-8"))
        status, _, body = self.h.request("POST", "/api/match", "[1, 2]", headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        status, _, _ = self.h.request("POST", "/api/match", "{}", headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 400)
        _, snap = self.h.get_json("/api/state")
        self.assertEqual(snap["run_state"], "idle")

    def test_post_too_large_is_400(self):
        big = '{"text": "' + "a" * MAX_BODY_BYTES + '"}'
        status, _, body = self.h.request("POST", "/api/note", big, headers={"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        self.assertIn("大きすぎ", body.decode("utf-8"))
        self.assertEqual(MAX_BODY_BYTES, 64 * 1024)

    def test_no_cors_headers(self):
        cases = [("GET", "/", None), ("GET", "/api/options", None), ("GET", "/api/state", None),
                 ("POST", "/api/control", {"command": "pause"}), ("OPTIONS", "/api/match", None)]
        for method, path, body in cases:
            with self.subTest(method=method, path=path):
                _, headers, _ = self.h.request(method, path, body,
                                               headers={"Origin": "http://evil.example"})
                self.assertFalse([k for k in headers if k.startswith("access-control-")], headers)

    def test_close_stops_listening(self):
        port = self.h.port
        self.h.server.close()
        self.h.server.close()          # 2回目は何もしない
        self.assertEqual(self.h.server.httpd.socket.fileno(), -1)
        with socket.socket() as s:     # ポートが解放されている
            s.bind(("127.0.0.1", port))


if __name__ == "__main__":
    unittest.main()
