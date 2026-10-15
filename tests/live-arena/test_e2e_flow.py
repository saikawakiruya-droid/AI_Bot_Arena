"""承認フロー・リアルタイムの遅延・決定性・性能の通しテスト(3.3, 3.4, 3.5, 3.6, 4.2, 4.4, 4.5, 9.3, 12.2)。

サーバーを 127.0.0.1 の空きポートで起動し、画面と同じ窓口(HTTP と配信)だけで操作する。
- 承認: エージェント+承認で提案が届くと自動で一時停止(承認)し、差し替え・承認・待機への変更で
  確定して元の再生状態に戻る。試合ログに「誰が決めたか」が残る(両ゲーム)。
- リアルタイム: 次の判断点までに届かなかった応答は待機になり、遅れた応答は実行されずに遅延とともに
  記録される(テスト用時計を進めて遅延を作る)。
- 決定性: 同期・両陣営エージェントの試合は、速さによらず同じリプレイで、既存の対戦と同じ結果。
- 性能: 最速で basic シナリオ1試合(配信の接続1本あり)が 2 秒以内に終わる(壁時計)。
"""
import json
import os
import threading
import time
import unittest

import helpers
from helpers import WAIT, GatedAgent, ServerHarness, is_saved_entry, read_jsonl, strip_cause
from agent_mock import AgentMock
from arena_interface.validate import validate_action, validate_replay
from live_arena.clock import RealClock
from live_arena.games import get_live_game
from live_arena.texts import DECIDED_BY_TEXT

GAMES = ("battlecats", "clash")
REPLACE_LINE = {"battlecats": "spawn swordsman", "clash": "train soldier"}
LATE_ACTION = {"battlecats": {"action": "spawn", "unit": "swordsman"},
               "clash": {"action": "train", "unit": "soldier"}}


def match_doc(game, operators=("agent", "agent"), max_ticks=60, speed="max", **extra):
    d = {"game": game, "scenario": "basic", "seed": 5, "max_ticks": max_ticks, "speed": speed,
         "sides": [{"operator": operators[0]}, {"operator": operators[1]}]}
    d.update(extra)
    return d


def logs_of(messages):
    return [m["data"] for m in messages if m["event"] == "log"]


class Recording:
    """SseReader を包み、読んだメッセージをすべて seen に残す(途中で条件待ちをしても記録を失わない)。"""

    def __init__(self, reader):
        self.reader, self.seen = reader, []

    def until(self, pred, limit=20000):
        out = self.reader.until(pred, limit)
        self.seen.extend(out)
        return out

    def close(self):
        self.reader.close()


class InstantWait:
    def decide(self, obs):
        return WAIT


class Base(unittest.TestCase):
    def post(self, path, body):
        status, data = self.h.post_json(path, body)
        self.assertEqual(status, 200, data)
        return data

    def control(self, command, **kw):
        return self.post("/api/control", dict(kw, command=command))

    def stream(self):
        s = Recording(self.h.open_stream())
        self.addCleanup(s.close)
        return s

    def saved_log(self, snap):
        return read_jsonl(os.path.join(self.h.out_dir, snap["saved"], "match_log.jsonl"))


class ApprovalFlowTest(Base):
    """4.2, 4.5, 9.3: 提案で自動一時停止 → 差し替え・承認・待機への変更 → 元の再生状態へ。"""

    def wait_proposal(self, stream, decision_id):
        """配信の状態で、陣営0の承認待ち(decision_id)と自動一時停止が届くまで読む。"""
        def pred(m):
            if m["event"] != "state":
                return False
            a = (m["data"].get("approvals") or [None])[0]
            return a is not None and a["decision_id"] == decision_id
        state = stream.until(pred)[-1]["data"]
        self.assertEqual((state["run_state"], state["pause_reason"]), ("paused", "approval"))
        self.assertEqual(state["waiting_for"], [{"player": 0, "what": "approval"}])
        self.assertTrue(state["approvals"][0]["proposal_text"])
        return state["approvals"][0]

    def test_approval_choices_over_http(self):
        for game in GAMES:
            with self.subTest(game=game):
                self.h = ServerHarness(self)
                self.run_approval(game)

    def run_approval(self, game):
        s = self.stream()
        self.post("/api/match", match_doc(game, operators=("agent_approval", "agent"), max_ticks=120))
        interval = self.h.get_json("/api/state")[1]["interval"]
        self.control("resume")
        # t0: 差し替え(play-console と同じコマンド行)
        first = self.wait_proposal(s, "t0p0")
        replaced = self.post("/api/approval", {"player": 0, "choice": "replace", "line": REPLACE_LINE[game]})
        self.assertEqual(replaced, {"ok": True})
        # 元の再生状態(再生中)へ戻り、次の判断点の提案でまた止まる
        second = self.wait_proposal(s, f"t{interval}p0")
        self.post("/api/approval", {"player": 0, "choice": "approve"})
        third = self.wait_proposal(s, f"t{2 * interval}p0")
        self.post("/api/approval", {"player": 0, "choice": "wait"})
        self.wait_proposal(s, f"t{3 * interval}p0")
        # 承認待ちの間に操作者をエージェントへ: 未確定の提案はそのまま実行される
        self.post("/api/operator", {"player": 0, "operator": "agent"})
        self.control("resume")
        final = self.h.wait_state(lambda x: x["run_state"] == "finished" and x["saved"] is not None)
        s.until(is_saved_entry)
        entries = logs_of(s.seen)
        self.assertEqual([e["seq"] for e in entries], list(range(1, len(entries) + 1)))

        decisions = {e["decision_id"]: e for e in entries if e["kind"] == "decision"}
        d0 = decisions["t0p0"]["data"]
        replace_action = {"battlecats": {"action": "spawn", "unit": "swordsman"},
                          "clash": {"action": "train", "unit": "soldier"}}[game]
        self.assertEqual((d0["decided_by"], d0["proposal"], d0["action"], d0["human_involved"]),
                         ("replaced", first["proposal"], replace_action, True))
        self.assertTrue(d0["valid"], d0)
        self.assertIn(DECIDED_BY_TEXT["replaced"], decisions["t0p0"]["text"])
        d1 = decisions[f"t{interval}p0"]["data"]
        self.assertEqual((d1["decided_by"], d1["action"]), ("approved", second["proposal"]))
        d2 = decisions[f"t{2 * interval}p0"]["data"]
        self.assertEqual((d2["decided_by"], d2["proposal"], d2["action"]), ("changed_to_wait", third["proposal"], WAIT))
        d3 = decisions[f"t{3 * interval}p0"]["data"]
        self.assertEqual((d3["operator"], d3["decided_by"]), ("agent", "agent"))
        for d in (d0, d1, d2, d3):
            self.assertIsInstance(d["latency_ms"], int)        # 3.5: 応答時間はすべての判断に
        # 差し替えた行動のイベントは差し替えの判断に結び付く
        ev0 = [e for e in entries if e["kind"] == "event" and e["decision_id"] == "t0p0"]
        self.assertTrue(ev0)
        self.assertTrue(all(decisions["t0p0"]["seq"] < e["seq"] for e in ev0))
        choices = [e["data"]["choice"] for e in entries if e["kind"] == "intervention" and e["data"]["type"] == "approval"]
        self.assertEqual(choices, ["replace", "approve", "wait"])
        # 9.3: 保存された試合ログで人間が関わった判断が機械的に区別できる
        body = self.saved_log(final)[1:-1]
        involved = sorted((b["decision_id"], b["data"]["decided_by"]) for b in body
                          if b["kind"] == "decision" and b["data"]["human_involved"])
        self.assertEqual(involved, sorted([("t0p0", "replaced"), (f"t{interval}p0", "approved"),
                                           (f"t{2 * interval}p0", "changed_to_wait")]))
        self.assertEqual(self.saved_log(final)[-1]["decisions"]["human_involved"], 3)
        s.close()


class RealtimeLateReplyTest(Base):
    """3.3, 3.4, 3.5: 次の判断点までに届かない応答は待機、遅れた応答は実行せず遅延とともに記録。"""

    def test_late_reply_becomes_wait(self):
        for game in GAMES:
            with self.subTest(game=game):
                self.run_late(game)

    def run_late(self, game):
        agents = []

        def make(config):
            pair = [GatedAgent(), InstantWait()]
            agents.append(pair)
            return pair

        self.h = ServerHarness(self, make_agents=make)
        self.addCleanup(lambda: [agents[0][0].release(WAIT) for _ in range(5)] if agents else None)
        s = self.stream()
        self.post("/api/match", match_doc(game, max_ticks=40, mode="realtime"))
        interval = self.h.get_json("/api/state")[1]["interval"]
        slow = agents[0][0]
        # t0: 判断点を開く(リアルタイムの最初の判断点は、まだ応答が無いので両陣営とも待機)
        self.control("next_decision")
        self.h.wait_state(lambda x: x["run_state"] == "paused" and x["pause_reason"] == "decision_point")
        self.assertTrue(slow.wait_called(1))
        # 後手の応答(即時)が試合スレッドに届いたことを配信で確かめてから次の判断点へ
        s.until(lambda m: m["event"] == "log" and m["data"]["kind"] == "agent"
                and m["data"]["data"]["type"] == "reply" and m["data"]["player"] == 1)
        self.control("next_decision")
        snap = self.h.wait_state(lambda x: x["run_state"] == "paused" and x["tick"] == interval)
        self.assertEqual(snap["pause_reason"], "decision_point")
        # 先手の応答は 1.5 秒かかって、次の判断点を過ぎてから届く
        self.h.clock.advance(1.5)
        slow.release(LATE_ACTION[game])
        self.assertEqual(validate_action(LATE_ACTION[game], game), [])
        late = s.until(lambda m: m["event"] == "log" and m["data"]["kind"] == "agent"
                       and m["data"]["data"]["type"] == "late_reply")[-1]["data"]
        self.assertEqual((late["player"], late["decision_id"], late["data"]["latency_ms"]), (0, "t0p0", 1500))
        self.assertIn("1500ms", late["text"])
        for _ in range(20):
            slow.release(WAIT)
        self.control("resume")
        final = self.h.wait_state(lambda x: x["run_state"] == "finished" and x["saved"] is not None)
        s.until(is_saved_entry)
        entries = logs_of(s.seen)
        decisions = {e["decision_id"]: e for e in entries if e["kind"] == "decision"}
        self.assertEqual([decisions[f"t0p{p}"]["data"]["decided_by"] for p in (0, 1)], ["late_wait", "late_wait"])
        d = decisions[f"t{interval}p0"]
        self.assertEqual((d["data"]["decided_by"], d["data"]["obs_tick"], d["data"]["action"]),
                         ("late_wait", 0, WAIT))
        self.assertIn(DECIDED_BY_TEXT["late_wait"], d["text"])
        # 後手は前の判断点の観測への応答を、この判断点で実行する(3.3)
        d1 = decisions[f"t{interval}p1"]["data"]
        self.assertEqual((d1["decided_by"], d1["obs_tick"]), ("agent", 0))
        self.assertIsInstance(d1["latency_ms"], int)
        # 遅れた応答の行動は実行されない
        p0_actions = [e["data"]["action"] for e in entries if e["kind"] == "decision" and e["player"] == 0]
        self.assertNotIn(LATE_ACTION[game], p0_actions)
        # 保存された試合ログにも遅延の記録が残る
        body = self.saved_log(final)[1:-1]
        saved_late = [b for b in body if b["kind"] == "agent" and b["data"]["type"] == "late_reply"]
        self.assertEqual([(b["decision_id"], b["data"]["latency_ms"]) for b in saved_late], [("t0p0", 1500)])
        s.close()


class SpeedDeterminismTest(Base):
    """3.6, 12.2: 同期・両陣営エージェントなら、速さによらず既存の対戦と同じ結果。"""

    def test_same_result_regardless_of_speed(self):
        for game in GAMES:
            with self.subTest(game=game):
                self.h = ServerHarness(self)
                replays = []
                for speed in ("max", "4x", "0.5x"):
                    self.post("/api/match", match_doc(game, max_ticks=150, speed=speed))
                    self.control("resume")
                    final = self.h.wait_state(lambda x: x["run_state"] == "finished" and x["saved"] is not None
                                              and x["speed"] == speed)
                    replays.append(read_jsonl(os.path.join(self.h.out_dir, final["saved"], "replay.jsonl")))
                self.assertEqual(replays[0], replays[1])
                self.assertEqual(replays[0], replays[2])
                self.assertEqual(validate_replay(replays[0]), [])
                spec = get_live_game(game).spec
                sc = spec.make_scenario("basic", 5, 150)
                name = spec.default_opponent
                expected = spec.run_match([AgentMock(spec.make_policy(name, sc, p)) for p in (0, 1)], sc)
                # リプレイの全行(header・状態・イベント・summary)が由来を除いて既存の対戦と同じ
                expected_lines = json.loads(json.dumps(expected.replay(), ensure_ascii=False))
                self.assertEqual(strip_cause(replays[0]), strip_cause(expected_lines))
                self.assertTrue(any("cause" in ln for ln in replays[0] if ln["type"] == "event"))


class PerformanceTest(Base):
    """最速で basic シナリオ1試合(配信の接続1本あり)が 2 秒以内に終わる(壁時計)。"""

    def test_basic_match_within_two_seconds(self):
        for game in GAMES:
            with self.subTest(game=game):
                self.h = ServerHarness(self, clock=RealClock())
                s = self.stream()
                errors = []

                def drain():
                    try:
                        s.until(is_saved_entry, limit=100000)
                    except Exception as e:  # 失敗はテストの本体で報告する
                        errors.append(e)

                reader = threading.Thread(target=drain, daemon=True)
                reader.start()
                start = time.perf_counter()
                self.post("/api/match", match_doc(game, max_ticks=None))
                self.control("resume")
                final = self.h.wait_state(lambda x: x["run_state"] == "finished" and x["saved"] is not None)
                elapsed = time.perf_counter() - start
                reader.join(timeout=5.0)
                self.assertFalse(reader.is_alive())
                self.assertEqual(errors, [])
                self.assertLess(elapsed, 2.0)
                self.assertEqual(final["max_ticks"], get_live_game(game).spec.make_scenario("basic").max_ticks)
                logs = logs_of(s.seen)
                self.assertEqual([e["seq"] for e in logs], list(range(1, len(logs) + 1)))
                self.assertEqual(logs[-1]["data"]["type"], "saved")


if __name__ == "__main__":
    unittest.main()
