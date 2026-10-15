"""DecisionCoordinator(同期・リアルタイム、エージェント・人間の操作者、予約、指示メモ)のテスト。

テスト用エージェント(GatedAgent)で応答のタイミングを固定し、応答は陣営ごとの受け取り口から
テストが取り出して on_agent_reply に渡す(本番の試合スレッドの受信箱と同じ役)。
"""
import json
import queue
import unittest

import helpers
from helpers import WAIT, GatedAgent
from arena_interface.validate import validate_observation
from live_arena.agents import AgentReply, AgentWorker
from live_arena.clock import FakeClock
from live_arena.config import ApprovalPolicy
from live_arena.decisions import (
    HUMAN_INVOLVED, DecisionCoordinator, DecisionRecord, NoPendingInput, SideRuntime)
from live_arena.logbook import LogBook

SPAWN = {"action": "spawn", "unit": "swordsman"}
ARCHER = {"action": "spawn", "unit": "archer"}


def obs(tick, player):
    return {"tick": tick, "player": player}


class Harness:
    def __init__(self, test, operators=("agent", "agent"), mode="sync", approval=None):
        self.agents = [GatedAgent(), GatedAgent()]
        self.inbox = [queue.Queue(), queue.Queue()]
        self.log = LogBook()
        self.sides = []
        for p in (0, 1):
            worker = AgentWorker(p, self.agents[p], FakeClock(), self.inbox[p].put)
            test.addCleanup(worker.close)
            self.sides.append(SideRuntime(player=p, operator=operators[p], worker=worker))
        self.c = DecisionCoordinator("battlecats", self.sides, mode, approval or ApprovalPolicy(), self.log)

    def open(self, tick, now=0.0, observations=None):
        return self.c.open(tick, observations or [obs(tick, 0), obs(tick, 1)], now)

    def answer(self, player, action=WAIT, error=None):
        """陣営のエージェントに1回分の応答を返させ、届いた AgentReply を返す(まだ渡さない)。"""
        self.agents[player].release(action, error)
        return self.inbox[player].get(timeout=5)

    def reply(self, player, action=WAIT, error=None, now=0.0):
        return self.c.on_agent_reply(self.answer(player, action, error), now)

    def agent_logs(self, type_=None):
        return [e for e in self.log.entries()
                if e.kind == "agent" and (type_ is None or e.data.get("type") == type_)]


class SyncAgentTests(unittest.TestCase):
    def test_unresolved_until_all_sides_reply(self):
        h = Harness(self)
        h.open(0)
        self.assertFalse(h.c.resolved())
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "agent"}, {"player": 1, "what": "agent"}])
        h.reply(1, ARCHER)
        self.assertFalse(h.c.resolved())
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "agent"}])
        h.reply(0, SPAWN)
        self.assertTrue(h.c.resolved())
        self.assertEqual(h.c.waiting_for(), [])
        recs = h.c.take()
        self.assertEqual([r.player for r in recs], [0, 1])          # 陣営0,1 の順
        self.assertEqual([r.action for r in recs], [SPAWN, ARCHER])
        for r in recs:
            self.assertIsInstance(r, DecisionRecord)
            self.assertEqual((r.decided_by, r.human_involved, r.mode, r.operator), ("agent", False, "sync", "agent"))
            self.assertEqual((r.obs_tick, r.exec_tick), (0, 0))
            self.assertEqual(r.decision_id, f"t0p{r.player}")
            self.assertIsInstance(r.latency_ms, int)
            self.assertEqual(r.proposal, SPAWN if r.player == 0 else ARCHER)
            self.assertIsNone(r.error)

    def test_agents_receive_observation_and_requests_are_logged(self):
        h = Harness(self)
        h.open(5)
        self.assertTrue(h.agents[0].wait_called(1))
        self.assertTrue(h.agents[1].wait_called(1))
        self.assertEqual(h.agents[0].calls[0], obs(5, 0))
        reqs = h.agent_logs("request")
        self.assertEqual([(e.player, e.decision_id, e.tick) for e in reqs], [(0, "t5p0", 5), (1, "t5p1", 5)])
        h.reply(0)
        h.reply(1)
        replies = h.agent_logs("reply")
        self.assertEqual(len(replies), 2)
        self.assertTrue(all("latency_ms" in e.data for e in replies))

    def test_take_requires_resolution_and_open_requires_taken(self):
        h = Harness(self)
        h.open(0)
        with self.assertRaises(RuntimeError):
            h.c.take()
        with self.assertRaises(RuntimeError):
            h.open(5)
        h.reply(0)
        h.reply(1)
        h.c.take()
        h.open(5)                      # 取り出した後は次の判断点を開ける
        self.assertFalse(h.c.resolved())

    def test_exception_becomes_error_wait_with_japanese_reason(self):
        h = Harness(self)
        h.open(0)
        h.reply(0, error=RuntimeError("boom"))
        h.reply(1, SPAWN)
        r0, r1 = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("error_wait", WAIT))
        self.assertIn("エラー", r0.error)
        self.assertIn("boom", r0.error)
        self.assertIsNone(r0.proposal)
        self.assertEqual(r1.decided_by, "agent")
        errs = h.agent_logs("error")
        self.assertEqual(len(errs), 1)
        self.assertIn("boom", errs[0].text)

    def test_timeout_and_http_errors_have_reasons(self):
        from arena_interface.http_client import AgentHttpError
        h = Harness(self)
        h.open(0)
        h.reply(0, error=TimeoutError("timed out"))
        h.reply(1, error=AgentHttpError(500))
        r0, r1 = h.c.take()
        self.assertIn("タイムアウト", r0.error)
        self.assertIn("HTTP 500", r1.error)

    def test_malformed_action_is_passed_to_engine(self):
        h = Harness(self)
        h.open(0)
        h.reply(0, "not-an-action")
        h.reply(1)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("agent", "not-an-action"))

    def test_unexpected_reply_is_discarded(self):
        h = Harness(self)
        h.open(0)
        stray = AgentReply(player=0, request_id="t99p0", action=SPAWN, error=None, latency_ms=7)
        h.c.on_agent_reply(stray, 0.0)
        self.assertFalse(h.c.resolved())
        late = h.agent_logs("late_reply")
        self.assertEqual(len(late), 1)
        self.assertEqual(late[0].data["latency_ms"], 7)


class RealtimeAgentTests(unittest.TestCase):
    def test_first_point_is_late_wait_and_reply_runs_at_next_point(self):
        h = Harness(self, mode="realtime")
        h.open(0)
        self.assertTrue(h.c.resolved())                # 応答を待たない
        recs = h.c.take()
        self.assertEqual([r.decided_by for r in recs], ["late_wait", "late_wait"])
        self.assertEqual([r.action for r in recs], [WAIT, WAIT])
        h.reply(0, SPAWN)                              # D1=0 の観測への応答が D2=5 の前に届く
        h.reply(1, ARCHER)
        self.assertEqual(h.agent_logs("late_reply"), [])
        h.open(5)
        r0, r1 = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.obs_tick, r0.exec_tick), ("agent", SPAWN, 0, 5))
        self.assertEqual((r1.decided_by, r1.action, r1.obs_tick, r1.exec_tick), ("agent", ARCHER, 0, 5))
        self.assertEqual(r0.mode, "realtime")
        self.assertIsInstance(r0.latency_ms, int)
        # D2 で今の観測を送っている
        self.assertTrue(h.agents[0].wait_called(2))
        self.assertEqual(h.agents[0].calls[1], obs(5, 0))

    def test_late_reply_is_logged_and_discarded_and_no_new_request_while_in_flight(self):
        h = Harness(self, operators=("agent", "human"), mode="realtime")
        h.open(0)                                      # r1 を送る
        h.c.take()
        self.assertTrue(h.agents[0].wait_called(1))
        h.open(5)                                      # r1 はまだ → late_wait、r2 は送らない
        r0, r1 = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("late_wait", WAIT))
        self.assertEqual(r1.decided_by, "no_input_wait")
        h.agents[0].release(SPAWN)                     # r1 の応答が D2 の後に届く
        late = h.inbox[0].get(timeout=5)
        self.assertEqual(late.request_id, "t0p0")
        h.c.on_agent_reply(late, 0.0)
        logs = h.agent_logs("late_reply")
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].data["request_id"], "t0p0")
        self.assertIn("latency_ms", logs[0].data)
        self.assertEqual(len(h.agents[0].calls), 1)    # 送信中は送っていない
        h.open(10)                                     # 遅れた応答は実行されない
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("late_wait", WAIT))
        self.assertTrue(h.agents[0].wait_called(2))    # 送信中でなくなったので今の観測を送る
        self.assertEqual(h.agents[0].calls[1]["tick"], 10)
        h.reply(0, SPAWN)
        h.open(15)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.obs_tick), ("agent", SPAWN, 10))

    def test_exception_is_error_wait_at_next_point(self):
        h = Harness(self, operators=("agent", "human"), mode="realtime")
        h.open(0)
        h.c.take()
        h.reply(0, error=RuntimeError("broken"))
        h.open(5)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.obs_tick), ("error_wait", WAIT, 0))
        self.assertIn("broken", r0.error)


class HumanOperatorTests(unittest.TestCase):
    def test_sync_waits_for_human_input(self):
        h = Harness(self, operators=("human", "agent"))
        h.open(0)
        h.reply(1)
        self.assertFalse(h.c.resolved())
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "human"}])
        self.assertEqual(h.agents[0].calls, [])        # 人間の陣営のエージェントは呼ばない
        h.c.on_human_action(0, SPAWN, 0.0)
        r0, r1 = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.human_involved, r0.operator),
                         ("human", SPAWN, True, "human"))
        self.assertIsNone(r0.proposal)
        self.assertIsNone(r0.latency_ms)

    def test_realtime_human_without_reservation_waits(self):
        h = Harness(self, operators=("human", "human"), mode="realtime")
        h.open(0)
        self.assertTrue(h.c.resolved())
        recs = h.c.take()
        self.assertEqual([(r.decided_by, r.action) for r in recs], [("no_input_wait", WAIT)] * 2)

    def test_human_action_without_waiting_is_rejected(self):
        h = Harness(self)
        h.open(0)
        with self.assertRaises(NoPendingInput) as cm:
            h.c.on_human_action(0, SPAWN, 0.0)
        self.assertIn("入力", str(cm.exception))

    def test_invalid_human_action_is_rejected(self):
        h = Harness(self, operators=("human", "human"))
        h.open(0)
        with self.assertRaises(ValueError):
            h.c.on_human_action(0, {"action": "dragon"}, 0.0)
        self.assertFalse(h.c.resolved())


class ReservationTests(unittest.TestCase):
    def test_reservation_wins_for_every_operator_and_is_used_once(self):
        for mode in ("sync", "realtime"):
            for op in ("agent", "human", "agent_approval"):
                with self.subTest(mode=mode, operator=op):
                    h = Harness(self, operators=(op, "human"), mode=mode)
                    h.sides[0].reservation = dict(SPAWN)
                    h.sides[1].reservation = dict(ARCHER)
                    h.open(0)
                    self.assertTrue(h.c.resolved())
                    r0, r1 = h.c.take()
                    self.assertEqual((r0.decided_by, r0.action, r0.human_involved), ("human", SPAWN, True))
                    self.assertEqual((r1.decided_by, r1.action), ("human", ARCHER))
                    self.assertIsNone(h.sides[0].reservation)
                    self.assertIsNone(h.sides[1].reservation)
                    h.open(5)                          # 2回目は使われない
                    recs = h.c.waiting_for() if not h.c.resolved() else []
                    if h.c.resolved():
                        r0b, r1b = h.c.take()
                        self.assertNotEqual(r0b.decided_by, "human")
                        self.assertEqual(r1b.decided_by, "no_input_wait")
                    else:
                        self.assertIn({"player": 1, "what": "human"}, recs)

    def test_sync_reservation_does_not_call_agent(self):
        h = Harness(self)
        h.sides[0].reservation = dict(SPAWN)
        h.open(0)
        h.reply(1)
        h.c.take()
        self.assertEqual(h.agents[0].calls, [])

    def test_reservation_resolves_after_waiting_human_via_human_action(self):
        h = Harness(self, operators=("human", "human"))
        h.open(0)
        h.c.on_human_action(0, SPAWN, 0.0)
        h.c.on_human_action(1, WAIT, 0.0)
        self.assertTrue(h.c.resolved())


class NoteTests(unittest.TestCase):
    def test_undelivered_notes_go_with_next_observation(self):
        h = Harness(self)
        h.sides[0].pending_notes.append({"note_id": 1, "tick": 0, "text": "左を守って"})
        h.sides[0].pending_notes.append({"note_id": 2, "tick": 0, "text": "節約して"})
        base = [obs(5, 0), obs(5, 1)]
        h.c.open(5, base, 0.0)
        self.assertTrue(h.agents[0].wait_called(1))
        self.assertTrue(h.agents[1].wait_called(1))
        sent0 = h.agents[0].calls[0]
        self.assertEqual(sent0["operator_notes"], [{"tick": 0, "text": "左を守って"}, {"tick": 0, "text": "節約して"}])
        self.assertNotIn("operator_notes", base[0])       # 元の観測は変えない
        self.assertIs(h.agents[1].calls[0], base[1])     # メモが無ければ元の観測そのもの
        self.assertEqual(h.sides[0].pending_notes, [])
        h.reply(0)
        h.reply(1)
        r0, r1 = h.c.take()
        self.assertEqual(r0.notes_delivered, [1, 2])
        self.assertEqual(r1.notes_delivered, [])
        h.open(10)                                       # 配達済みは再送しない
        self.assertTrue(h.agents[0].wait_called(2))
        self.assertNotIn("operator_notes", h.agents[0].calls[1])

    def test_notes_wait_while_side_is_human(self):
        h = Harness(self, operators=("human", "agent"))
        h.sides[0].pending_notes.append({"note_id": 1, "tick": 0, "text": "メモ"})
        h.open(0)
        h.c.on_human_action(0, WAIT, 0.0)
        h.reply(1)
        r0, _ = h.c.take()
        self.assertEqual(r0.notes_delivered, [])
        self.assertEqual(len(h.sides[0].pending_notes), 1)

    def test_realtime_notes_belong_to_record_that_executes_reply(self):
        h = Harness(self, operators=("agent", "human"), mode="realtime")
        h.sides[0].pending_notes.append({"note_id": 3, "tick": 0, "text": "急いで"})
        h.open(0)
        r0, _ = h.c.take()
        self.assertEqual(r0.notes_delivered, [])
        h.reply(0, SPAWN)
        h.open(5)
        r0, _ = h.c.take()
        self.assertEqual(r0.notes_delivered, [3])

    def test_observation_with_notes_passes_contract(self):
        path = helpers.ROOT / "arena-interface" / "samples" / "observation_battlecats.json"
        sample = json.loads(path.read_text(encoding="utf-8"))
        h = Harness(self)
        h.sides[0].pending_notes.append({"note_id": 1, "tick": 0, "text": "左を守って"})
        h.c.open(sample["tick"], [sample, sample], 0.0)
        self.assertTrue(h.agents[0].wait_called(1))
        self.assertEqual(validate_observation(h.agents[0].calls[0], "battlecats"), [])


class ChangeTests(unittest.TestCase):
    def test_operator_change_applies_to_undecided_decision(self):
        h = Harness(self)
        h.open(0)
        h.reply(1)
        h.c.set_operator(0, "human")                     # 応答待ちの判断から人間に
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "human"}])
        h.c.on_human_action(0, SPAWN, 0.0)
        r0, r1 = h.c.take()
        self.assertEqual((r0.decided_by, r0.operator, r0.action), ("human", "human", SPAWN))
        self.assertEqual(r1.operator, "agent")
        h.reply(0, ARCHER)                               # 元の依頼への応答は捨てる
        self.assertEqual(len(h.agent_logs("late_reply")), 1)

    def test_operator_change_does_not_touch_resolved_decision(self):
        h = Harness(self)
        h.open(0)
        h.reply(0, SPAWN)
        h.c.set_operator(0, "human")
        h.reply(1)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.operator), ("agent", "agent"))
        h.open(5)                                        # 次の判断点からは人間
        self.assertIn({"player": 0, "what": "human"}, h.c.waiting_for())

    def test_human_to_agent_sends_observation(self):
        h = Harness(self, operators=("human", "human"))
        h.open(0)
        h.c.set_operator(0, "agent")
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "agent"}, {"player": 1, "what": "human"}])
        self.assertTrue(h.agents[0].wait_called(1))
        h.reply(0, SPAWN)
        h.c.on_human_action(1, WAIT, 0.0)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("agent", SPAWN))

    def test_mode_change_applies_from_next_point(self):
        h = Harness(self)
        h.open(0)
        h.c.set_mode("realtime")
        self.assertFalse(h.c.resolved())                 # 開いている判断は同期のまま
        h.reply(0)
        h.reply(1)
        recs = h.c.take()
        self.assertEqual([r.mode for r in recs], ["sync", "sync"])
        h.open(5)
        self.assertTrue(h.c.resolved())                  # リアルタイム: 待たない
        recs = h.c.take()
        self.assertEqual([(r.mode, r.decided_by) for r in recs], [("realtime", "late_wait")] * 2)

    def test_realtime_to_sync_discards_in_flight_reply(self):
        h = Harness(self, operators=("agent", "human"), mode="realtime")
        h.open(0)                                        # 依頼 t0p0 は送信中
        h.c.take()
        h.c.set_mode("sync")
        h.open(5)                                        # 同期: 新しい依頼 t5p0(t0p0 は期限切れ)
        h.c.on_human_action(1, WAIT, 0.0)
        self.assertIsNone(h.reply(0, SPAWN))             # t0p0 への応答は遅れた応答として捨てる
        self.assertEqual(len(h.agent_logs("late_reply")), 1)
        self.assertFalse(h.c.resolved())
        h.reply(0, ARCHER)                               # t5p0 への応答で確定
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.obs_tick), ("agent", ARCHER, 5))
        h.c.set_mode("realtime")
        h.open(10)                                       # 古い応答が後で実行されない
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "late_wait")

    def test_human_involved_set(self):
        self.assertEqual(HUMAN_INVOLVED, {"human", "approved", "replaced", "changed_to_wait"})


if __name__ == "__main__":
    unittest.main()
