"""HTTP と配信(SSE)を通した観戦・介入の通しテスト(1.6, 2.6, 5.4, 7.1, 7.3, 7.5, 7.7, 9.1, 9.2, 12.4)。

サーバーを 127.0.0.1 の空きポートで起動し(時計は FakeClock、試合は最速)、画面と同じ窓口だけで
試合の開始 → 次の判断点まで → 予約 → 最速で再開 → 終了を両ゲームで行う。配信で受け取った記録から
「判断の記録の後に同じ判断 ID のイベントが届く」「行動に由来しないイベントは判断 ID が無い」
「最後に受け取った番号での再接続で欠けも重複もない」を確かめ、保存された試合ログとリプレイを読む。
介入の通し(一時停止・コマ送り・人間の入力・操作者の切り替え・速さの変更)も両ゲームで行う。
"""
import os
import unittest

import helpers
from helpers import Script, ServerHarness, is_saved_entry, read_jsonl
from arena_interface.validate import validate_replay
from live_arena.games import get_live_game
from live_arena.texts import NO_CAUSE

# 予約に使うコマンド行(play-console と同じ書き方。引数なしで1行で決まるもの)
RESERVE_LINE = {"battlecats": "spawn swordsman", "clash": "train soldier"}


def match_doc(game, operators=("agent", "agent"), max_ticks=120, speed="max", **extra):
    d = {"game": game, "scenario": "basic", "seed": 3, "max_ticks": max_ticks, "speed": speed,
         "sides": [{"operator": operators[0]}, {"operator": operators[1]}]}
    d.update(extra)
    return d


def logs_of(messages):
    return [m for m in messages if m["event"] == "log"]


class E2EBase:
    game = None

    def setUp(self):
        self.h = ServerHarness(self)

    def post(self, path, body):
        status, data = self.h.post_json(path, body)
        self.assertEqual(status, 200, data)
        return data

    def control(self, command, **kw):
        return self.post("/api/control", dict(kw, command=command))

    def stream(self, last_event_id=None):
        s = self.h.open_stream(last_event_id=last_event_id)
        self.addCleanup(s.close)
        self.assertEqual(s.status, 200)
        return s

    def assert_attribution(self, entries):
        """判断とイベントの結び付きを確かめる(7.1, 7.3, 7.4, 7.5)。"""
        decisions = {}
        same_tick = later_tick = 0
        last_decision_seq = 0
        for e in entries:
            if e["kind"] == "decision":
                self.assertEqual(e["decision_id"], e["data"]["decision_id"])
                self.assertNotIn(e["decision_id"], decisions)       # 判断の記録は1回だけ
                decisions[e["decision_id"]] = e
                last_decision_seq = e["seq"]
                continue
            if e["kind"] != "event":
                continue
            ev = e["data"]["event"]
            cause = ev.get("cause")
            did = e["decision_id"]
            with self.subTest(seq=e["seq"], event=ev.get("event")):
                if did is None:
                    # 行動に由来しない: 由来の行動番号が無く、表示もそれと分かる
                    self.assertTrue(cause is None or cause.get("action_seq") is None, ev)
                    self.assertIn(NO_CAUSE, e["text"])
                    continue
                # 由来する判断の記録が先に届いている
                self.assertIn(did, decisions, "判断の記録より先にイベントが届いた")
                d = decisions[did]
                self.assertLess(d["seq"], e["seq"])
                self.assertIn(f"由来: {did}", e["text"])
                if cause is not None and cause.get("action_seq") is not None:
                    self.assertEqual(cause["action_seq"], d["data"]["action_seq"])
                if e["tick"] == d["data"]["exec_tick"] and ev.get("tick") == d["data"]["exec_tick"]:
                    # 判断の処理中に起きたイベントは、次の判断の記録より前に届く(発生と同時)
                    if d["seq"] == last_decision_seq:
                        same_tick += 1
                elif e["tick"] > d["data"]["exec_tick"]:
                    later_tick += 1
        self.assertGreater(same_tick, 0, "判断の直後に届いたイベントがありません")
        self.assertGreater(later_tick, 0, "後の tick のイベントが元の判断に結び付いていません")
        ends = [e for e in entries if e["kind"] == "event" and e["data"]["event"]["event"] == "match_end"]
        self.assertEqual(len(ends), 1)
        self.assertIsNone(ends[0]["decision_id"])
        return decisions


class SpectateAndReserveMixin(E2EBase):
    def test_spectate_reserve_and_reconnect(self):
        first = self.stream()
        self.assertEqual(self.post("/api/match", match_doc(self.game)), {"ok": True, "match_id": 1})

        # 1.6: 一時停止の状態で tick 0 の盤面と状態
        _, snap = self.h.get_json("/api/state")
        self.assertEqual((snap["run_state"], snap["tick"], snap["game"]), ("paused", 0, self.game))
        self.assertTrue(snap["board"] and snap["status_lines"])
        interval = snap["interval"]

        # 2.6: 次の判断点まで(tick 0 の判断点を開いて確定する前に止まる)
        self.control("next_decision")
        snap = self.h.wait_state(lambda s: s["run_state"] == "paused" and s["pause_reason"] == "decision_point")
        self.assertEqual(snap["tick"], 0)
        seen = first.until(lambda m: m["event"] == "log" and m["data"]["seq"] >= snap["last_seq"])
        self.assertEqual(seen[0]["event"], "reset")
        received = logs_of(seen)
        self.assertFalse([m for m in received if m["data"]["kind"] == "decision"])   # まだ確定していない
        first.close()                                                                 # 接続が途切れる

        # 5.4: 予約(tick 0 の判断はエージェントが待っているので、次の判断点で1回だけ使われる)
        line = RESERVE_LINE[self.game]
        reserved = self.post("/api/reserve", {"player": 0, "line": line})["action"]
        self.assertEqual(self.h.get_json("/api/state")[1]["reservations"], [reserved, None])
        self.control("speed", speed="max")
        self.control("resume")
        final = self.h.wait_state(lambda s: s["run_state"] == "finished" and s["saved"] is not None)
        self.assertFalse(final["result"]["aborted"])
        self.assertEqual(final["tick"], final["result"]["summary"]["ticks"])

        # 7.7: 最後に受け取った番号で再接続すると、続きだけが欠けも重複もなく届く
        last = received[-1]
        again = self.stream(last_event_id=last["id"])
        rest = again.until(is_saved_entry, limit=20000)
        self.assertNotIn("reset", [m["event"] for m in rest])
        received += logs_of(rest)
        seqs = [m["data"]["seq"] for m in received]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))
        self.assertTrue(all(m["id"] == f"1:{m['data']['seq']}" for m in received))
        entries = [m["data"] for m in received]

        decisions = self.assert_attribution(entries)
        # 予約は次の判断点で1回だけ実行され「人間」と記録される
        d_res = decisions[f"t{interval}p0"]["data"]
        self.assertEqual((d_res["decided_by"], d_res["reserved"], d_res["action"]), ("human", True, reserved))
        self.assertTrue(d_res["human_involved"])
        self.assertTrue(d_res["valid"], d_res)
        self.assertEqual(decisions[f"t{2 * interval}p0"]["data"]["decided_by"], "agent")
        self.assertEqual(decisions["t0p0"]["data"]["decided_by"], "agent")
        others = [d for d in decisions.values() if d["decision_id"] != f"t{interval}p0"]
        self.assertTrue(all(d["data"]["decided_by"] == "agent" for d in others))
        # 予約で実行した行動のイベントが、その判断に結び付いて届いている
        res_events = [e for e in entries if e["kind"] == "event" and e["decision_id"] == f"t{interval}p0"]
        self.assertTrue(res_events)
        # 介入(次の判断点まで・予約・速さ・再開)も発生順に届いている(7.6)
        kinds = [e["data"]["type"] for e in entries if e["kind"] == "intervention"]
        self.assertEqual(kinds, ["next_decision", "reserve", "speed", "resume"])
        reserve_seq = next(e["seq"] for e in entries if e["kind"] == "intervention" and e["data"]["type"] == "reserve")
        self.assertLess(reserve_seq, decisions[f"t{interval}p0"]["seq"])

        # 9.1, 9.2: 試合ログ(JSONL)とリプレイの保存
        folder = final["saved"]
        log_lines = read_jsonl(os.path.join(folder, "match_log.jsonl"))
        head, body, foot = log_lines[0], log_lines[1:-1], log_lines[-1]
        self.assertEqual((head["type"], head["game"], head["scenario"], head["seed"]),
                         ("header", self.game, "basic", 3))
        self.assertEqual(foot["type"], "footer")
        # 保存の記録(最後の1件)を除いて、配信で受け取った記録と同じ
        self.assertEqual([dict(b) for b in body], [dict({"type": "entry"}, **e) for e in entries[:-1]])
        self.assertEqual(entries[-1]["data"]["type"], "saved")
        self.assertEqual(foot["summary"], final["result"]["summary"])
        self.assertEqual(foot["decisions"], {"total": len(decisions), "human_involved": 1})
        self.assertFalse(foot["aborted"])
        with open(os.path.join(folder, "match_log.jsonl"), encoding="utf-8") as f:
            self.assertNotIn(self.h.out_dir, f.read())       # ローカルの絶対パスを書かない
        replay = read_jsonl(os.path.join(folder, "replay.jsonl"))
        self.assertEqual(validate_replay(replay), [])
        self.assertEqual(replay[0]["game"], self.game)

        # 3.7: ログに残った「実行された行動の列」だけで再実行すると同じ結果
        executed = [[], []]
        for e in entries:
            if e["kind"] == "decision":
                executed[e["player"]].append(e["data"]["action"])
        spec = get_live_game(self.game).spec
        again_result = spec.run_match([Script(executed[0]), Script(executed[1])],
                                      spec.make_scenario("basic", 3, 120))
        self.assertEqual(again_result.summary, foot["summary"])

    def test_intervention_flow(self):
        """一時停止・人間の入力・コマ送り・次の判断点まで・操作者の切り替え・速さの変更(2.3-2.6, 4.1, 4.6)。"""
        s = self.stream()
        self.post("/api/match", match_doc(self.game, operators=("human", "agent"), max_ticks=120, speed="1x"))
        self.control("resume")
        # 同期・人間の操作者は、予約が無ければ入力を待つ(tick は進まない)
        snap = self.h.wait_state(lambda x: x["run_state"] == "holding")
        self.assertEqual((snap["tick"], snap["waiting_for"]), (0, [{"player": 0, "what": "human"}]))
        self.control("pause")
        self.h.wait_state(lambda x: x["run_state"] == "paused" and x["pause_reason"] == "user")
        action = self.post("/api/reserve", {"player": 0, "line": RESERVE_LINE[self.game]})["action"]
        snap = self.h.get_json("/api/state")[1]
        self.assertEqual((snap["tick"], snap["waiting_for"], snap["reservations"]), (0, [], [None, None]))
        # コマ送り: 判断を適用してちょうど 1 tick 進む
        self.control("step")
        snap = self.h.wait_state(lambda x: x["run_state"] == "paused" and x["pause_reason"] == "step")
        self.assertEqual(snap["tick"], 1)
        # 次の判断点まで: 人間の入力を待つ前に止まる
        self.control("next_decision")
        snap = self.h.wait_state(lambda x: x["run_state"] == "paused" and x["pause_reason"] == "decision_point")
        self.assertEqual((snap["tick"], snap["waiting_for"]), (snap["interval"], [{"player": 0, "what": "human"}]))
        # 操作者の切り替えは未確定の判断から効く
        self.post("/api/operator", {"player": 0, "operator": "agent"})
        self.control("speed", speed="2x")
        self.control("resume")
        final = self.h.wait_state(lambda x: x["run_state"] == "finished" and x["saved"] is not None)
        self.assertEqual(final["operators"], ["agent", "agent"])
        entries = [m["data"] for m in logs_of(s.until(is_saved_entry, limit=20000))]
        self.assertEqual([e["seq"] for e in entries], list(range(1, len(entries) + 1)))
        p0 = [e["data"] for e in entries if e["kind"] == "decision" and e["player"] == 0]
        self.assertEqual((p0[0]["decision_id"], p0[0]["decided_by"], p0[0]["action"]), ("t0p0", "human", action))
        self.assertEqual((p0[1]["decision_id"], p0[1]["operator"], p0[1]["decided_by"]),
                         (f"t{final['interval']}p0", "agent", "agent"))
        self.assertTrue(all(d["decided_by"] == "agent" for d in p0[1:]))
        kinds = [(e["data"]["type"], e["tick"]) for e in entries if e["kind"] == "intervention"]
        i = final["interval"]
        self.assertEqual(kinds, [("resume", 0), ("pause", 0), ("reserve", 0), ("step", 0), ("next_decision", 1),
                                 ("operator", i), ("speed", i), ("resume", i)])
        self.assert_attribution(entries)
        foot = read_jsonl(os.path.join(final["saved"], "match_log.jsonl"))[-1]
        self.assertEqual(foot["decisions"]["human_involved"], 1)


class BattlecatsE2ETest(SpectateAndReserveMixin, unittest.TestCase):
    game = "battlecats"


class ClashE2ETest(SpectateAndReserveMixin, unittest.TestCase):
    game = "clash"


if __name__ == "__main__":
    unittest.main()
