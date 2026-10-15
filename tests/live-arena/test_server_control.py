"""LiveServer の操作と介入の窓口のテスト。

127.0.0.1 の空きポートで起動し(時計は FakeClock、試合は最速)、テストの終わりに必ず止める。
コマンド行の解釈は play-console の build_menu / parse_line と同じ結果・同じ日本語の理由になることを確かめる。
"""
import unittest

import helpers
from helpers import WAIT, GatedAgent, ServerHarness
from play_console.commands import ArgRequest, ParseError, build_menu, parse_line
from play_console.messages import help_text


def match_doc(game="battlecats", operators=("human", "human"), speed="max", max_ticks=20, **extra):
    d = {"game": game, "scenario": "basic", "seed": 1, "max_ticks": max_ticks, "speed": speed,
         "sides": [{"operator": operators[0]}, {"operator": operators[1]}]}
    d.update(extra)
    return d


def console_parse(snap, player, line):
    """play-console の規則での解釈結果(行動・ArgRequest・Meta、または ParseError の理由)。"""
    game, obs, cat = snap["game"], snap["observations"][player], snap["catalog"]
    try:
        return parse_line(game, line, build_menu(game, obs, cat), obs, cat)
    except ParseError as e:
        return str(e)


class Base(unittest.TestCase):
    operators = ("human", "human")
    game = "battlecats"

    def setUp(self):
        self.h = ServerHarness(self)

    def start(self, **kw):
        status, body = self.h.post_json("/api/match", match_doc(self.game, self.operators, **kw))
        self.assertEqual(status, 200, body)
        return body

    def state(self):
        return self.h.get_json("/api/state")[1]

    def assert_error(self, result, status, *words):
        code, body = result
        self.assertEqual(code, status, body)
        self.assertIs(body["ok"], False)
        for w in words:
            self.assertIn(w, body["error"])
        return body["error"]


class MatchTest(Base):
    def test_start(self):
        body = self.start()
        self.assertEqual(body, {"ok": True, "match_id": 1})
        snap = self.state()
        self.assertEqual((snap["match_id"], snap["run_state"], snap["tick"]), (1, "paused", 0))
        self.assertEqual(snap["operators"], ["human", "human"])

    def test_bad_config_is_400_with_choices(self):
        self.assert_error(self.h.post_json("/api/match", {"game": "nope"}), 400, "nope", "選べる値", "battlecats")
        self.assert_error(self.h.post_json("/api/match", match_doc(scenario="zzz")), 400, "zzz")
        doc = match_doc()
        doc["sides"][0] = {"operator": "human", "agent": {"kind": "http", "url": "http://example.com/decide"}}
        self.assert_error(self.h.post_json("/api/match", doc), 400)
        doc["sides"][0] = {"operator": "boss"}
        self.assert_error(self.h.post_json("/api/match", doc), 400, "操作者", "選べる値")
        self.assertEqual(self.state()["run_state"], "idle")

    def test_start_while_in_progress_is_409(self):
        self.start()
        self.assert_error(self.h.post_json("/api/match", match_doc()), 409, "終了")
        self.assertEqual(self.h.post_json("/api/control", {"command": "end"}), (200, {"ok": True}))
        snap = self.h.wait_state(lambda s: s["run_state"] == "finished")
        self.assertTrue(snap["result"]["aborted"])
        self.assertEqual(self.h.post_json("/api/match", match_doc())[1]["match_id"], 2)


class ControlTest(Base):
    operators = ("agent", "agent")

    def test_without_match_is_409(self):
        self.assert_error(self.h.post_json("/api/control", {"command": "pause"}), 409, "試合がありません")

    def test_progress_commands(self):
        self.start()
        post = lambda body: self.h.post_json("/api/control", body)
        self.assert_error(post({"command": "pause"}), 409, "一時停止")
        self.assertEqual(post({"command": "step"}), (200, {"ok": True}))
        snap = self.h.wait_state(lambda s: s["run_state"] == "paused" and s["tick"] == 1)
        self.assertEqual(snap["tick"], 1)
        self.assertEqual(post({"command": "next_decision"})[0], 200)
        self.h.wait_state(lambda s: s["run_state"] == "paused" and s["pause_reason"] == "decision_point")
        self.assertEqual(post({"command": "speed", "speed": "2x"})[0], 200)
        self.assertEqual(self.state()["speed"], "2x")
        self.assert_error(post({"command": "speed", "speed": "9x"}), 400, "9x", "選べる値")
        self.assertEqual(post({"command": "mode", "mode": "realtime"})[0], 200)
        self.assertEqual(self.state()["mode"], "realtime")
        self.assert_error(post({"command": "mode", "mode": "turbo"}), 400, "turbo", "選べる値")
        self.assertEqual(post({"command": "speed", "speed": "max"})[0], 200)
        self.assertEqual(post({"command": "resume"})[0], 200)      # 最速で最後まで
        snap = self.h.wait_state(lambda s: s["run_state"] == "finished")
        self.assertEqual(snap["tick"], snap["max_ticks"])
        self.assertFalse(snap["result"]["aborted"])
        self.assert_error(post({"command": "resume"}), 409, "終わっています")

    def test_unknown_or_missing_command_is_400(self):
        self.start()
        self.assert_error(self.h.post_json("/api/control", {"command": "explode"}), 400, "explode", "選べる値", "pause")
        self.assert_error(self.h.post_json("/api/control", {}), 400, "選べる値")
        self.assert_error(self.h.post_json("/api/control", {"command": "operator"}), 400, "選べる値")


class OperatorTest(Base):
    def test_change_operator(self):
        self.start()
        self.assertEqual(self.h.post_json("/api/operator", {"player": 1, "operator": "agent_approval"}),
                         (200, {"ok": True}))
        self.assertEqual(self.state()["operators"], ["human", "agent_approval"])
        self.assert_error(self.h.post_json("/api/operator", {"player": 0, "operator": "boss"}), 400, "boss", "選べる値")
        self.assert_error(self.h.post_json("/api/operator", {"player": 2, "operator": "agent"}), 400, "陣営")
        self.assert_error(self.h.post_json("/api/operator", {"player": True, "operator": "agent"}), 400, "陣営")


class ReserveTest(Base):
    def test_reserve_and_cancel(self):
        self.start()
        snap = self.state()
        item = next(i for i in build_menu("battlecats", snap["observations"][0], snap["catalog"])
                    if i.action == "spawn")
        status, body = self.h.post_json("/api/reserve", {"player": 0, "line": item.command})
        self.assertEqual(status, 200, body)
        expected = console_parse(snap, 0, item.command)
        self.assertEqual(body, {"ok": True, "action": expected})
        self.assertEqual(self.state()["reservations"], [expected, None])
        # 番号での指定も play-console と同じ
        status, body = self.h.post_json("/api/reserve", {"player": 1, "line": str(item.number)})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["action"], console_parse(snap, 1, str(item.number)))
        self.assertEqual(self.h.post_json("/api/reserve/cancel", {"player": 0}), (200, {"ok": True}))
        self.assertIsNone(self.state()["reservations"][0])
        self.assert_error(self.h.post_json("/api/reserve/cancel", {"player": 0}), 409, "予約")

    def test_parse_errors_match_play_console(self):
        self.start()
        snap = self.state()
        for line in ("fly", "spawn dragon", "99", "spawn swordsman extra", "status", "quit", "   "):
            with self.subTest(line=line):
                code, body = self.h.post_json("/api/reserve", {"player": 0, "line": line})
                self.assertEqual(code, 400, body)
                expected = console_parse(snap, 0, line)
                if isinstance(expected, str):
                    self.assertEqual(body["error"], expected)
                else:   # status / quit はこの画面では使えない
                    self.assertIn("使えません", body["error"])
        self.assertEqual(self.state()["reservations"], [None, None])

    def test_missing_argument_prompts_like_play_console(self):
        self.start()
        snap = self.state()
        req = console_parse(snap, 0, "spawn")
        self.assertIsInstance(req, ArgRequest)
        error = self.assert_error(self.h.post_json("/api/reserve", {"player": 0, "line": "spawn"}), 400)
        self.assertIn(req.prompt, error)

    def test_help_returns_play_console_help(self):
        self.start()
        snap = self.state()
        code, body = self.h.post_json("/api/reserve", {"player": 0, "line": "help"})
        self.assertEqual(code, 400)
        expected = help_text("battlecats", snap["catalog"], snap["observations"][0])
        self.assertEqual(body["help"], expected)
        self.assertIn(expected, body["error"])

    def test_bad_requests(self):
        self.assert_error(self.h.post_json("/api/reserve", {"player": 0, "line": "wait"}), 409, "試合がありません")
        self.start()
        self.assert_error(self.h.post_json("/api/reserve", {"player": 0}), 400, "コマンド")
        self.assert_error(self.h.post_json("/api/reserve", {"player": 0, "line": 5}), 400, "コマンド")
        self.assert_error(self.h.post_json("/api/reserve", {"player": "a", "line": "wait"}), 400, "陣営")
        self.assert_error(self.h.post_json("/api/reserve/cancel", {"player": 3}), 400, "陣営")


class ClashReserveTest(Base):
    game = "clash"

    def test_clash_lines(self):
        self.start()
        snap = self.state()
        req = console_parse(snap, 0, "build tower")
        self.assertIsInstance(req, ArgRequest)
        error = self.assert_error(self.h.post_json("/api/reserve", {"player": 0, "line": "build tower"}), 400)
        self.assertIn(req.prompt, error)
        bad = console_parse(snap, 0, "build tower x 1")
        self.assertIsInstance(bad, str)
        self.assertEqual(self.assert_error(self.h.post_json("/api/reserve", {"player": 0, "line": "build tower x 1"}), 400), bad)
        code, body = self.h.post_json("/api/reserve", {"player": 0, "line": "wait"})
        self.assertEqual((code, body), (200, {"ok": True, "action": WAIT}))


class NoteTest(Base):
    def test_note(self):
        self.start()
        self.assertEqual(self.h.post_json("/api/note", {"player": 0, "text": "城を守って"}),
                         (200, {"ok": True, "note_id": 1}))
        self.assertEqual(self.h.post_json("/api/note", {"player": 1, "text": "攻めて"})[1]["note_id"], 2)
        self.assert_error(self.h.post_json("/api/note", {"player": 0, "text": "   "}), 400, "空")
        self.assert_error(self.h.post_json("/api/note", {"player": 0}), 400, "空")
        self.assert_error(self.h.post_json("/api/note", {"player": 0, "text": "あ" * 1001}), 400, "1000")
        self.assert_error(self.h.post_json("/api/note", {"player": 5, "text": "x"}), 400, "陣営")


class ApprovalTest(unittest.TestCase):
    def setUp(self):
        self.pairs = []
        self.h = ServerHarness(self, make_agents=self._agents)
        self.addCleanup(self._release_all)

    def _agents(self, config):
        pair = [GatedAgent(), GatedAgent()]
        self.pairs.append(pair)
        return pair

    def _release_all(self):
        for pair in self.pairs:
            for a in pair:
                for _ in range(6):
                    a.release(WAIT)

    def test_approval_choices(self):
        post = self.h.post_json
        self.assertEqual(post("/api/match", match_doc(operators=("agent_approval", "agent")))[0], 200)
        stream = self.h.open_stream()
        self.addCleanup(stream.close)
        code, body = post("/api/approval", {"player": 0, "choice": "approve"})
        self.assertEqual(code, 409, body)
        self.assertIn("承認待ち", body["error"])
        self.assertEqual(post("/api/control", {"command": "next_decision"})[0], 200)
        a0, a1 = self.pairs[0]
        self.assertTrue(a0.wait_called(1) and a1.wait_called(1))
        a1.release(WAIT)
        a0.release(WAIT)                      # 提案は待機
        snap = self.h.wait_state(lambda s: (s.get("approvals") or [None])[0] is not None)
        self.assertEqual(snap["run_state"], "paused")
        code, body = post("/api/approval", {"player": 0, "choice": "maybe"})
        self.assertEqual(code, 400)
        self.assertIn("選べる値", body["error"])
        code, body = post("/api/approval", {"player": 0, "choice": "replace"})
        self.assertEqual(code, 400)
        self.assertIn("コマンド", body["error"])
        code, body = post("/api/approval", {"player": 0, "choice": "replace", "line": "fly"})
        self.assertEqual((code, body["error"]), (400, console_parse(snap, 0, "fly")))
        item = next(i for i in build_menu("battlecats", snap["observations"][0], snap["catalog"])
                    if i.action == "spawn")
        code, body = post("/api/approval", {"player": 0, "choice": "replace", "line": item.command})
        self.assertEqual((code, body), (200, {"ok": True}))
        code, body = post("/api/approval", {"player": 0, "choice": "approve"})
        self.assertEqual(code, 409)
        self.assertEqual(post("/api/control", {"command": "step"})[0], 200)
        msgs = stream.until(lambda m: m["event"] == "log" and m["data"]["kind"] == "decision"
                            and m["data"]["data"].get("player") == 0)
        record = msgs[-1]["data"]["data"]
        self.assertEqual(record["decided_by"], "replaced")
        self.assertEqual(record["action"], console_parse(snap, 0, item.command))


if __name__ == "__main__":
    unittest.main()
