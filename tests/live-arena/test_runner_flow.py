"""MatchRunner の流れのテスト: エージェント応答の受け取り、承認の自動一時停止と復帰、終了時の保存、内部エラー。"""
import os
import pathlib
import tempfile
import unittest
from unittest import mock

import helpers
from helpers import WAIT
from live_arena.session import ArenaSession
from test_runner import Harness

SPAWN = {"action": "spawn", "unit": "swordsman"}
ARCHER = {"action": "spawn", "unit": "archer"}


def system(h, kind):
    return [e for e in h.log.entries() if e.kind == "system" and e.data["type"] == kind]


def decided(h):
    return {e.decision_id: e.data["decided_by"] for e in h.log.entries() if e.kind == "decision"}


class ReplyTest(unittest.TestCase):
    def test_agent_reply_reaches_decision_through_inbox(self):
        h = Harness(self, gated=True)
        h.start(max_ticks=10)
        agents = h.agents[-1]
        h.submit("resume")
        h.wait_state("holding", tick=0)
        agents[1].release(WAIT)
        snap = h.wait_for(lambda s: [w["player"] for w in s["waiting_for"]] == [0])
        self.assertEqual(snap["tick"], 0)
        agents[0].release(SPAWN)
        self.assertTrue(agents[0].wait_called(2))
        h.wait_state("holding", tick=5)
        dec = next(e for e in h.log.entries() if e.kind == "decision" and e.decision_id == "t0p0")
        self.assertEqual((dec.data["decided_by"], dec.data["action"], dec.data["valid"]), ("agent", SPAWN, True))
        replies = [e for e in h.log.entries() if e.kind == "agent" and e.data["type"] == "reply"]
        self.assertEqual(len(replies), 2)


class ApprovalTest(unittest.TestCase):
    def start(self, h):
        h.start(max_ticks=10, operators=("agent_approval", "agent"))
        h.submit("resume")
        return h.agents[-1]

    def test_proposal_auto_pauses_and_choice_restores_play(self):
        h = Harness(self, gated=True)
        agents = self.start(h)
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        snap = h.wait_state("paused", pause_reason="approval")
        self.assertEqual(snap["tick"], 0)
        self.assertEqual(snap["approvals"][0]["decision_id"], "t0p0")
        self.assertEqual([w["what"] for w in snap["waiting_for"]], ["approval"])
        self.assertEqual(h.clock.now(), 0.0)
        res = h.submit("approval", player=0, choice="approve")
        self.assertTrue(res.ok)
        self.assertNotEqual(h.runner.snapshot()["run_state"], "paused")   # 元の再生状態(再生中)へ
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        h.wait_state("paused", pause_reason="approval", tick=5)
        self.assertAlmostEqual(h.clock.now(), 1.0, places=6)              # 1x の再生に戻っていた
        self.assertTrue(h.submit("approval", player=0, choice="replace", action=ARCHER).ok)
        h.wait_state("finished", tick=10)
        self.assertEqual(decided(h), {"t0p0": "approved", "t0p1": "agent", "t5p0": "replaced", "t5p1": "agent"})
        types = [e.data["type"] for e in h.log.entries() if e.kind == "intervention"]
        self.assertEqual(types, ["resume", "approval", "approval"])       # 自動の停止・復帰は利用者の操作ではない

    def test_user_pause_is_not_undone_by_approval(self):
        h = Harness(self, gated=True)
        agents = self.start(h)
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        h.wait_state("paused", pause_reason="approval")
        self.assertTrue(h.submit("pause").ok)                              # 利用者が改めて一時停止
        self.assertEqual(h.runner.snapshot()["pause_reason"], "user")
        self.assertTrue(h.submit("approval", player=0, choice="wait").ok)
        snap = h.runner.snapshot()
        self.assertEqual((snap["run_state"], snap["pause_reason"]), ("paused", "user"))
        self.assertTrue(h.submit("resume").ok)
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        h.wait_state("paused", pause_reason="approval", tick=5)
        self.assertEqual(decided(h)["t0p0"], "changed_to_wait")

    def test_proposal_while_user_paused_stays_user_paused(self):
        h = Harness(self, gated=True)
        agents = self.start(h)
        h.wait_state("holding", tick=0)
        self.assertTrue(h.submit("pause").ok)
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        snap = h.wait_for(lambda s: s["approvals"][0] is not None)
        self.assertEqual((snap["run_state"], snap["pause_reason"]), ("paused", "user"))
        self.assertTrue(h.submit("approval", player=0, choice="approve").ok)
        snap = h.runner.snapshot()
        self.assertEqual((snap["run_state"], snap["pause_reason"], snap["tick"]), ("paused", "user", 0))

    def test_proposal_while_paused_auto_pauses_on_resume(self):
        h = Harness(self, gated=True)
        h.start(max_ticks=10, operators=("agent_approval", "agent"))
        agents = h.agents[-1]
        self.assertTrue(h.submit("next_decision").ok)
        h.wait_state("paused", pause_reason="decision_point")
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        h.wait_for(lambda s: s["approvals"][0] is not None)               # 一時停止中に提案が届く
        self.assertTrue(h.submit("resume").ok)
        snap = h.wait_state("paused", pause_reason="approval")            # 再開すると承認待ちで止まる
        self.assertEqual(snap["tick"], 0)
        self.assertTrue(h.submit("approval", player=0, choice="approve").ok)
        self.assertNotEqual(h.runner.snapshot()["run_state"], "paused")   # 元の再生状態(再生中)へ
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        h.wait_state("paused", pause_reason="approval", tick=5)
        self.assertEqual(decided(h)["t0p0"], "approved")

    def test_resume_after_approval_pause_does_not_pause_again(self):
        h = Harness(self, gated=True)
        agents = self.start(h)
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        h.wait_state("paused", pause_reason="approval")
        self.assertTrue(h.submit("resume").ok)                             # 承認せずに再開した
        h.wait_state("holding", tick=0)

    def test_remaining_time_is_computed_when_state_is_read(self):
        h = Harness(self, gated=True)
        h.start(max_ticks=10, operators=("agent_approval", "agent"), approval={"timeout_s": 10})
        agents = h.agents[-1]
        self.assertTrue(h.submit("next_decision").ok)        # 判断点で止め、テスト用時計を進めない
        h.wait_state("paused", pause_reason="decision_point")
        agents[1].release(WAIT)
        agents[0].release(SPAWN)
        snap = h.wait_for(lambda s: s["approvals"][0] is not None)
        self.assertAlmostEqual(snap["approvals"][0]["remaining_s"], 10.0)
        self.assertAlmostEqual(snap["approvals"][0]["deadline"], 10.0)
        h.clock.advance(4.0)                                  # 状態の配信が無くても、読むたびに残り時間が減る
        self.assertAlmostEqual(h.runner.snapshot()["approvals"][0]["remaining_s"], 6.0)
        h.clock.advance(7.0)
        self.assertEqual(h.runner.snapshot()["approvals"][0]["remaining_s"], 0.0)
        self.assertAlmostEqual(snap["approvals"][0]["remaining_s"], 10.0)   # 以前に読んだ辞書は書き換えない

    def test_approval_without_proposal_is_409(self):
        h = Harness(self)
        h.start()
        res = h.submit("approval", player=0, choice="approve")
        self.assertEqual((res.ok, res.status), (False, 409))
        self.assertIn("承認待ち", res.error)


class SaveTest(unittest.TestCase):
    def test_saves_once_at_the_end_and_shows_where(self):
        h = Harness(self)
        h.start(max_ticks=10, speed="max")
        h.submit("resume")
        snap = h.wait_for(lambda s: s["run_state"] == "finished" and s["saved"] is not None)
        self.assertEqual(snap["saved"], os.listdir(h.out_dir)[0])            # プロジェクトの外: フォルダ名だけ
        folder = pathlib.Path(h.out_dir) / snap["saved"]
        self.assertTrue((folder / "match_log.jsonl").is_file())
        self.assertTrue((folder / "replay.jsonl").is_file())
        self.assertEqual(os.listdir(h.out_dir), [folder.name])
        self.assertIsNone(snap["save_error"])
        self.assertFalse(snap["result"]["aborted"])
        saved = system(h, "saved")
        self.assertEqual(len(saved), 1)
        self.assertIn("保存", saved[0].text)
        self.assertEqual(saved[0].data["folder"], snap["saved"])
        for text in (saved[0].text, *map(str, saved[0].data.values())):
            self.assertNotIn(h.out_dir, text)                               # ローカルの絶対パスを出さない
        self.assertGreater(saved[0].seq, system(h, "match_end")[0].seq)
        self.assertEqual(h.states[-1]["saved"], snap["saved"])
        self.assertEqual(h.submit("end").status, 409)                     # 終わった試合は2回保存しない
        self.assertEqual(len(os.listdir(h.out_dir)), 1)

    def test_saved_inside_project_is_shown_relative_to_it(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        out_dir = root / "live-arena" / "runs"
        with mock.patch("live_arena.runner.PROJECT_ROOT", root):
            h = Harness(self, out_dir=str(out_dir))
        h.start()
        self.assertTrue(h.submit("end").ok)
        snap = h.runner.snapshot()
        name = os.listdir(out_dir)[0]
        self.assertEqual(snap["saved"], f"live-arena/runs/{name}")
        saved = system(h, "saved")[0]
        self.assertIn(f"live-arena/runs/{name}", saved.text)
        self.assertEqual(saved.data["log"], f"live-arena/runs/{name}/match_log.jsonl")
        self.assertEqual(saved.data["replay"], f"live-arena/runs/{name}/replay.jsonl")
        for text in (snap["saved"], saved.text, *map(str, saved.data.values())):
            self.assertNotIn(tmp.name, text)

    def test_aborted_match_is_saved(self):
        h = Harness(self)
        h.start()
        self.assertTrue(h.submit("end").ok)
        snap = h.runner.snapshot()
        self.assertEqual(snap["run_state"], "finished")
        self.assertIsNotNone(snap["saved"])
        self.assertTrue(snap["result"]["aborted"])

    def test_save_failure_shows_reason_and_keeps_result(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        blocker = pathlib.Path(tmp.name) / "not_a_folder"
        blocker.write_text("x", encoding="utf-8")                          # フォルダを作れない保存先
        h = Harness(self, out_dir=str(blocker))
        h.start()
        self.assertTrue(h.submit("end").ok)
        snap = h.runner.snapshot()
        self.assertEqual(snap["run_state"], "finished")
        self.assertIsNone(snap["saved"])
        self.assertIn("保存", snap["save_error"])
        for shown in (snap["save_error"], system(h, "save_failed")[0].text):   # 理由にもローカルの絶対パスを出さない
            self.assertNotIn(tmp.name, shown)
            self.assertNotIn(tmp.name.replace("\\", "\\\\"), shown)
        self.assertIsNotNone(snap["result"])                               # 結果の表示は続ける
        failed = system(h, "save_failed")
        self.assertEqual(len(failed), 1)
        self.assertIn("保存できませんでした", failed[0].text)


class InternalErrorTest(unittest.TestCase):
    def test_unexpected_exception_is_logged_and_aborts(self):
        h = Harness(self)
        h.start(max_ticks=10, speed="max")
        with mock.patch.object(ArenaSession, "advance_tick", side_effect=RuntimeError("boom")):
            h.submit("resume")
            snap = h.wait_for(lambda s: s["run_state"] == "finished" and (s["saved"] or s["save_error"]))
        self.assertTrue(snap["result"]["aborted"])
        self.assertIsNotNone(snap["saved"])
        errors = system(h, "internal_error")
        self.assertEqual(len(errors), 1)
        self.assertIn("内部エラー", errors[0].text)
        self.assertIn("boom", errors[0].text)
        self.assertTrue(h.start().ok)                                      # 試合スレッドは生きている
        self.assertEqual(h.runner.snapshot()["match_id"], 2)


if __name__ == "__main__":
    unittest.main()
