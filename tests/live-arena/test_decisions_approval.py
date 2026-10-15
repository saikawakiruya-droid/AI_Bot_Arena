"""DecisionCoordinator の承認モード(承認・差し替え・待機への変更・期限切れ)のテスト。"""
import unittest

import helpers  # noqa: F401
from helpers import WAIT
from live_arena.config import ApprovalPolicy
from live_arena.decisions import ApprovalEvent, NoPendingApproval
from test_decisions import ARCHER, SPAWN, Harness


def approval_harness(test, mode="sync", operators=("agent_approval", "agent"), **policy):
    return Harness(test, operators=operators, mode=mode, approval=ApprovalPolicy(**policy))


class SyncApprovalTests(unittest.TestCase):
    def proposed(self, **policy):
        h = approval_harness(self, **policy)
        h.open(10)
        h.reply(1)
        event = h.reply(0, SPAWN, now=1.0)
        return h, event

    def test_proposal_requests_auto_pause_and_waits(self):
        h, event = self.proposed()
        self.assertEqual(event, ApprovalEvent(player=0, decision_id="t10p0"))
        self.assertFalse(h.c.resolved())
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "approval"}])
        approvals = h.c.approvals(1.0)
        self.assertEqual(approvals[0]["decision_id"], "t10p0")
        self.assertEqual(approvals[0]["proposal"], SPAWN)
        self.assertIsNone(approvals[0]["remaining_s"])
        self.assertIsNone(approvals[1])
        self.assertIsNone(h.c.next_deadline())

    def test_approve(self):
        h, _ = self.proposed()
        h.c.on_approval(0, "approve", None, 2.0)
        r0, r1 = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.proposal, r0.human_involved, r0.operator),
                         ("approved", SPAWN, SPAWN, True, "agent_approval"))
        self.assertIsInstance(r0.latency_ms, int)
        self.assertEqual(r1.decided_by, "agent")

    def test_replace(self):
        h, _ = self.proposed()
        with self.assertRaises(ValueError):            # 形式に合わない差し替えは受け付けない
            h.c.on_approval(0, "replace", {"action": "dragon"}, 2.0)
        with self.assertRaises(ValueError):
            h.c.on_approval(0, "replace", None, 2.0)
        self.assertFalse(h.c.resolved())
        h.c.on_approval(0, "replace", ARCHER, 2.0)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.proposal, r0.human_involved),
                         ("replaced", ARCHER, SPAWN, True))

    def test_change_to_wait(self):
        h, _ = self.proposed()
        h.c.on_approval(0, "wait", None, 2.0)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.proposal), ("changed_to_wait", WAIT, SPAWN))

    def test_unknown_choice_is_rejected(self):
        h, _ = self.proposed()
        with self.assertRaises(ValueError):
            h.c.on_approval(0, "maybe", None, 2.0)

    def test_no_pause_when_disabled(self):
        h, event = self.proposed(pause_on_proposal=False)
        self.assertIsNone(event)
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "approval"}])

    def test_deadline_wait(self):
        h, event = self.proposed(timeout_s=3.0, on_timeout="wait")
        self.assertIsNone(event)                       # 期限つき: 試合を止めずに期限まで待つ
        self.assertEqual(h.c.next_deadline(), 4.0)
        self.assertEqual(h.c.approvals(2.5)[0]["remaining_s"], 1.5)
        h.c.on_tick(3.9)
        self.assertFalse(h.c.resolved())
        h.c.on_tick(4.0)
        self.assertTrue(h.c.resolved())
        self.assertIsNone(h.c.next_deadline())
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.proposal, r0.human_involved),
                         ("timeout_wait", WAIT, SPAWN, False))

    def test_deadline_execute(self):
        h, _ = self.proposed(timeout_s=3.0, on_timeout="execute")
        h.c.on_tick(5.0)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.human_involved), ("timeout_executed", SPAWN, False))

    def test_human_choice_before_deadline_wins(self):
        h, _ = self.proposed(timeout_s=3.0, on_timeout="execute")
        h.c.on_approval(0, "wait", None, 2.0)
        h.c.on_tick(10.0)
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "changed_to_wait")

    def test_error_is_wait_without_approval(self):
        h = approval_harness(self)
        h.open(0)
        h.reply(1)
        event = h.reply(0, error=RuntimeError("boom"))
        self.assertIsNone(event)
        self.assertTrue(h.c.resolved())
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("error_wait", WAIT))
        with self.assertRaises(NoPendingApproval):
            h.c.on_approval(0, "approve", None, 0.0)

    def test_approval_without_pending_is_rejected_in_japanese(self):
        h = approval_harness(self)
        with self.assertRaises(NoPendingApproval) as cm:   # 判断点が無い
            h.c.on_approval(0, "approve", None, 0.0)
        self.assertIn("承認待ち", str(cm.exception))
        h.open(0)                                          # 応答待ち(提案はまだ無い)
        with self.assertRaises(NoPendingApproval):
            h.c.on_approval(0, "replace", ARCHER, 0.0)
        with self.assertRaises(NoPendingApproval):         # 操作者がエージェントの陣営
            h.c.on_approval(1, "approve", None, 0.0)
        self.assertFalse(h.c.resolved())

    def test_operator_change_while_waiting_approval(self):
        h, _ = self.proposed()
        h.c.set_operator(0, "agent")                       # 承認なしに変えると提案どおり
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.operator), ("agent", SPAWN, "agent"))

    def test_operator_change_to_approval_applies_to_waiting_reply(self):
        h = Harness(self)
        h.open(0)
        h.c.set_operator(0, "agent_approval")              # 応答待ちの判断から承認つきに
        h.reply(1)
        event = h.reply(0, SPAWN)
        self.assertEqual(event, ApprovalEvent(0, "t0p0"))
        h.c.on_approval(0, "approve", None, 0.0)
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "approved")


class RealtimeApprovalTests(unittest.TestCase):
    def test_proposal_on_arrival_and_chosen_before_point(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"))
        self.assertEqual(h.open(0), [])
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "late_wait")
        event = h.reply(0, SPAWN, now=1.0)                 # 届いた時点で承認待ち
        self.assertEqual(event, ApprovalEvent(player=0, decision_id="t0p0"))
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "approval"}])
        h.c.on_approval(0, "replace", ARCHER, 1.5)
        self.assertEqual(h.c.waiting_for(), [])
        h.open(5)
        self.assertTrue(h.c.resolved())
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.proposal, r0.obs_tick, r0.exec_tick),
                         ("replaced", ARCHER, SPAWN, 0, 5))

    def test_undecided_at_point_is_held_until_decided(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"))
        h.open(0)
        h.c.take()
        h.reply(0, SPAWN)
        h.open(5)
        self.assertFalse(h.c.resolved())                   # 判断点で未決 → 確定まで保持
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "approval"}])
        h.c.on_approval(0, "approve", None, 0.0)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action, r0.exec_tick), ("approved", SPAWN, 5))

    def test_deadline_before_point(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"),
                             timeout_s=2.0, on_timeout="execute")
        h.open(0)
        h.c.take()
        self.assertIsNone(h.reply(0, SPAWN, now=1.0))      # 期限つき: 自動一時停止しない
        self.assertEqual(h.c.next_deadline(), 3.0)
        h.c.on_tick(3.0)
        h.open(5)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("timeout_executed", SPAWN))

    def test_held_ticket_expires(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"),
                             timeout_s=2.0, on_timeout="wait")
        h.open(0)
        h.c.take()
        h.reply(0, SPAWN, now=1.0)
        h.open(5, now=1.5)
        self.assertFalse(h.c.resolved())
        h.c.on_tick(3.0)
        r0, _ = h.c.take()
        self.assertEqual((r0.decided_by, r0.action), ("timeout_wait", WAIT))

    def test_no_reply_is_late_wait(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"))
        h.open(0)
        h.c.take()
        h.open(5)
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "late_wait")

    def test_error_is_wait_without_approval(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"))
        h.open(0)
        h.c.take()
        self.assertIsNone(h.reply(0, error=RuntimeError("boom")))
        self.assertEqual(h.c.waiting_for(), [])
        with self.assertRaises(NoPendingApproval):
            h.c.on_approval(0, "approve", None, 0.0)
        h.open(5)
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "error_wait")

    def test_reply_from_agent_operator_needs_approval_after_switch(self):
        h = Harness(self, operators=("agent", "human"), mode="realtime")
        h.open(0)
        h.c.take()
        h.reply(0, SPAWN)                                  # エージェントの操作者として届いた応答
        h.c.set_operator(0, "agent_approval")
        events = h.open(5)                                 # 未確定の判断から承認つき
        self.assertEqual(events, [ApprovalEvent(0, "t5p0")])
        self.assertFalse(h.c.resolved())
        h.c.on_approval(0, "approve", None, 0.0)
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "approved")

    def test_switch_to_sync_does_not_pause_on_old_proposal(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"))
        h.open(0)
        h.c.take()
        h.c.set_mode("sync")
        h.open(5)                                          # 同期で tick 5 を開いている
        self.assertIsNone(h.reply(0, SPAWN))               # t0p0 の古い提案で一時停止しない
        self.assertEqual(h.c.waiting_for(), [{"player": 0, "what": "agent"}, {"player": 1, "what": "human"}])
        self.assertEqual(h.reply(0, ARCHER), ApprovalEvent(0, "t5p0"))

    def test_reservation_over_decided_proposal_is_logged(self):
        h = approval_harness(self, mode="realtime", operators=("agent_approval", "human"))
        h.open(0)
        h.c.take()
        h.reply(0, SPAWN)
        h.c.on_approval(0, "replace", ARCHER, 0.0)        # 判断点の前に差し替え済み
        h.sides[0].reservation = {"action": "wait"}
        h.open(5)
        r0, _ = h.c.take()
        self.assertEqual(r0.decided_by, "human")           # 予約が優先
        logs = h.agent_logs("discarded_proposal")
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].data["request_id"], "t0p0")
        self.assertEqual(logs[0].data["decided_by"], "replaced")
        self.assertIn("予約", logs[0].text)
        self.assertIn("破棄", logs[0].text)


if __name__ == "__main__":
    unittest.main()
