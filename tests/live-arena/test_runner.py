"""MatchRunner(試合スレッドと進行の操作)のテスト。

時計は FakeClock(期限つきの待ちは時刻を進めて即座に戻る)なので、速さの計算を壁時計の時間を
かけずに確かめられる。エージェントの応答のタイミングを決めたいテストは GatedAgent を使う。
"""
import tempfile
import time
import unittest

import helpers
from helpers import WAIT, GatedAgent
from live_arena.clock import FakeClock
from live_arena.runner import Command, CommandResult, MatchRunner


def doc(game="battlecats", scenario="basic", max_ticks=10, operators=("agent", "agent"), mode="sync",
        speed=None, approval=None):
    d = {"game": game, "scenario": scenario, "max_ticks": max_ticks, "mode": mode,
         "sides": [{"operator": operators[0]}, {"operator": operators[1]}]}
    if speed is not None:
        d["speed"] = speed
    if approval is not None:
        d["approval"] = approval
    return d


class Harness:
    """MatchRunner を FakeClock で起動し、配信の呼び出し(新しい試合・状態)を記録する。"""

    def __init__(self, test, gated=False, out_dir=None):
        self.clock = FakeClock()
        self.matches = []
        self.states = []
        self.agents = []
        if out_dir is None:
            tmp = tempfile.TemporaryDirectory()
            test.addCleanup(tmp.cleanup)
            out_dir = tmp.name
        self.out_dir = out_dir
        make_agents = self._gated if gated else None
        self.runner = MatchRunner(self.clock, lambda mid, log: self.matches.append((mid, log)),
                                  self.states.append, out_dir, make_agents=make_agents)
        self.runner.start()
        test.addCleanup(self.close)

    def _gated(self, config):
        pair = [GatedAgent(), GatedAgent()]
        self.agents.append(pair)
        return pair

    def close(self):
        for pair in self.agents:   # 待っているエージェントのスレッドをほどく
            for a in pair:
                for _ in range(4):
                    a.release(WAIT)
        self.runner.close()

    @property
    def log(self):
        return self.matches[-1][1]

    def submit(self, name, **args):
        return self.runner.submit(Command(name, args))

    def start(self, **kw):
        res = self.submit("start", config=doc(**kw))
        assert res.ok, res
        return res

    def wait_for(self, pred, timeout=5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            snap = self.runner.snapshot()
            if pred(snap):
                return snap
            time.sleep(0.002)
        raise AssertionError(f"条件が満たされませんでした: {self.runner.snapshot().get('run_state')} "
                             f"tick {self.runner.snapshot().get('tick')}")

    def wait_state(self, state, **fields):
        return self.wait_for(lambda s: s.get("run_state") == state
                             and all(s.get(k) == v for k, v in fields.items()))

    def interventions(self):
        return [e.data["type"] for e in self.log.entries() if e.kind == "intervention"]

    def decisions(self):
        return [e.decision_id for e in self.log.entries() if e.kind == "decision"]


class StartTest(unittest.TestCase):
    def test_idle_before_any_match(self):
        h = Harness(self)
        snap = h.runner.snapshot()
        self.assertEqual(snap["run_state"], "idle")
        self.assertIsNone(snap["match_id"])
        res = h.submit("resume")
        self.assertEqual((res.ok, res.status), (False, 409))
        self.assertIn("試合", res.error)

    def test_start_is_paused_at_tick_zero(self):
        h = Harness(self)
        res = h.start()
        self.assertIsInstance(res, CommandResult)
        snap = h.runner.snapshot()
        self.assertEqual((snap["run_state"], snap["tick"], snap["match_id"]), ("paused", 0, 1))
        self.assertEqual(snap["speed"], "1x")
        self.assertIn("board", snap)
        self.assertEqual([m for m, _ in h.matches], [1])
        self.assertEqual(h.states[-1]["run_state"], "paused")    # 開始直後の tick 0 を配信
        self.assertEqual(h.states[-1]["tick"], 0)
        self.assertEqual(h.log.entries()[0].data["type"], "match_start")
        self.assertEqual(h.clock.now(), 0.0)

    def test_new_match_while_in_progress_is_rejected(self):
        h = Harness(self)
        h.start()
        res = h.submit("start", config=doc())
        self.assertEqual((res.ok, res.status), (False, 409))
        self.assertIn("終了", res.error)
        self.assertEqual(h.runner.snapshot()["match_id"], 1)
        h.submit("end")
        h.wait_state("finished")
        self.assertTrue(h.start().ok)
        self.assertEqual(h.runner.snapshot()["match_id"], 2)
        self.assertEqual([m for m, _ in h.matches], [1, 2])

    def test_invalid_config_is_400_in_japanese(self):
        h = Harness(self)
        res = h.submit("start", config=doc(scenario="nope"))
        self.assertEqual((res.ok, res.status), (False, 400))
        self.assertIn("選べる値", res.error)
        self.assertEqual(h.runner.snapshot()["run_state"], "idle")

    def test_unknown_command_and_bad_speed_are_400(self):
        h = Harness(self)
        h.start()
        res = h.submit("fly")
        self.assertEqual((res.ok, res.status), (False, 400))
        res = h.submit("speed", speed="3x")
        self.assertEqual((res.ok, res.status), (False, 400))
        self.assertIn("選べる値", res.error)


class SpeedTest(unittest.TestCase):
    def run_ten_ticks(self, speed):
        h = Harness(self)
        h.start(max_ticks=10)
        if speed != "1x":
            self.assertTrue(h.submit("speed", speed=speed).ok)
        self.assertTrue(h.submit("resume").ok)
        snap = h.wait_state("finished")
        self.assertEqual(snap["tick"], 10)
        return h.clock.now()

    def test_1x_is_five_ticks_per_second(self):
        self.assertAlmostEqual(self.run_ten_ticks("1x"), 2.0, places=6)

    def test_speed_ratios(self):
        self.assertAlmostEqual(self.run_ten_ticks("0.5x"), 4.0, places=6)
        self.assertAlmostEqual(self.run_ten_ticks("2x"), 1.0, places=6)
        self.assertAlmostEqual(self.run_ten_ticks("4x"), 0.5, places=6)

    def test_max_speed_does_not_wait(self):
        self.assertEqual(self.run_ten_ticks("max"), 0.0)

    def test_speed_change_applies_from_next_tick_and_is_logged(self):
        h = Harness(self, gated=True)
        h.start(max_ticks=10)
        agents = h.agents[-1]
        h.submit("resume")
        for a in agents:
            a.release(WAIT)                       # tick 0 の判断
        for a in agents:
            self.assertTrue(a.wait_called(2))     # tick 5 の判断点で応答待ち
        h.wait_state("holding", tick=5)
        self.assertAlmostEqual(h.clock.now(), 1.0, places=6)
        self.assertTrue(h.submit("speed", speed="4x").ok)
        self.assertEqual(h.runner.snapshot()["speed"], "4x")
        for a in agents:
            a.release(WAIT)
        h.wait_state("finished")
        self.assertAlmostEqual(h.clock.now(), 1.0 + 5 * 0.05, places=6)
        speed = [e for e in h.log.entries() if e.kind == "intervention" and e.data["type"] == "speed"]
        self.assertEqual(len(speed), 1)
        self.assertEqual((speed[0].data["speed"], speed[0].tick), ("4x", 5))


class PauseStepTest(unittest.TestCase):
    def test_paused_does_not_advance(self):
        h = Harness(self)
        h.start()
        for _ in range(3):
            self.assertTrue(h.submit("mode", mode="sync").ok)   # 試合スレッドを何度か回す
        snap = h.runner.snapshot()
        self.assertEqual((snap["run_state"], snap["tick"]), ("paused", 0))
        self.assertEqual(h.clock.now(), 0.0)
        self.assertEqual(h.decisions(), [])

    def test_pause_stops_running_and_resume_continues(self):
        h = Harness(self, gated=True)
        h.start(max_ticks=10)
        agents = h.agents[-1]
        h.submit("resume")
        h.wait_state("holding", tick=0)
        self.assertTrue(h.submit("pause").ok)
        self.assertEqual(h.runner.snapshot()["pause_reason"], "user")
        for a in agents:
            a.release(WAIT)
        for a in agents:
            for _ in range(2):
                a.release(WAIT)
        time.sleep(0.02)                     # 応答は届くが、一時停止中は tick を進めない
        snap = h.runner.snapshot()
        self.assertEqual((snap["run_state"], snap["tick"]), ("paused", 0))
        self.assertEqual(h.submit("pause").status, 409)
        self.assertTrue(h.submit("resume").ok)
        h.wait_state("finished", tick=10)
        self.assertEqual(h.interventions(), ["resume", "pause", "resume"])

    def test_step_advances_exactly_one_tick(self):
        h = Harness(self)
        h.start()
        self.assertTrue(h.submit("step").ok)
        snap = h.wait_state("paused", tick=1)
        self.assertEqual(snap["pause_reason"], "step")
        self.assertEqual(h.decisions(), ["t0p0", "t0p1"])   # tick 0 の判断を確定してから進む
        self.assertTrue(h.submit("step").ok)
        h.wait_state("paused", tick=2)
        time.sleep(0.02)
        self.assertEqual(h.runner.snapshot()["tick"], 2)
        self.assertEqual(h.clock.now(), 0.0)                # コマ送りは待ち時間を入れない
        self.assertEqual(h.interventions(), ["step", "step"])

    def test_step_and_next_decision_need_pause(self):
        h = Harness(self, gated=True)
        h.start()
        h.submit("resume")
        h.wait_state("holding")
        self.assertEqual(h.submit("step").status, 409)
        self.assertEqual(h.submit("next_decision").status, 409)
        self.assertEqual(h.submit("resume").status, 409)

    def test_next_decision_stops_before_resolving(self):
        h = Harness(self)
        h.start()
        self.assertTrue(h.submit("next_decision").ok)
        snap = h.wait_state("paused", pause_reason="decision_point")
        self.assertEqual(snap["tick"], 0)                   # tick 0 の判断点を開いた位置
        time.sleep(0.02)
        self.assertEqual(h.decisions(), [])                 # まだ確定しない
        interval = snap["interval"]
        self.assertTrue(h.submit("next_decision").ok)
        snap = h.wait_state("paused", tick=interval)
        self.assertEqual(snap["pause_reason"], "decision_point")
        self.assertEqual(h.decisions(), ["t0p0", "t0p1"])
        self.assertEqual(h.clock.now(), 0.0)                # 待ち時間を入れない
        requests = [e for e in h.log.entries() if e.kind == "agent" and e.data["type"] == "request"]
        self.assertEqual(len(requests), 4)                  # tick 5 の観測もすでに送った


class HoldingAndEndTest(unittest.TestCase):
    def test_unresolved_decision_holds_tick_and_accepts_pause_and_end(self):
        h = Harness(self, gated=True)
        h.start(max_ticks=10)
        h.submit("resume")
        snap = h.wait_state("holding", tick=0)
        self.assertEqual(sorted(w["player"] for w in snap["waiting_for"]), [0, 1])
        time.sleep(0.02)
        self.assertEqual(h.runner.snapshot()["tick"], 0)
        self.assertEqual(h.clock.now(), 0.0)
        self.assertTrue(h.submit("pause").ok)
        self.assertTrue(h.submit("resume").ok)
        h.wait_state("holding", tick=0)
        self.assertTrue(h.submit("end").ok)
        snap = h.wait_state("finished")
        self.assertTrue(snap["result"]["aborted"])
        self.assertEqual(h.interventions().count("end"), 1)
        self.assertEqual(h.submit("resume").status, 409)

    def test_end_while_paused_aborts_and_logs_result(self):
        h = Harness(self)
        h.start()
        self.assertTrue(h.submit("end").ok)
        snap = h.runner.snapshot()
        self.assertEqual(snap["run_state"], "finished")
        self.assertTrue(snap["result"]["aborted"])
        ends = [e for e in h.log.entries() if e.kind == "system" and e.data["type"] == "match_end"]
        self.assertEqual(len(ends), 1)
        self.assertTrue(ends[0].data["aborted"])
        self.assertEqual(h.submit("end").status, 409)

    def test_both_games_run_to_the_end_at_max_speed(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                h = Harness(self)
                h.start(game=game, scenario="short", max_ticks=None, speed="max")
                h.submit("resume")
                snap = h.wait_state("finished")
                self.assertEqual(snap["tick"], 20)
                self.assertFalse(snap["result"]["aborted"])


class RealtimeMaxSpeedTest(unittest.TestCase):
    def test_fast_agent_replies_are_applied_at_max_speed(self):
        """リアルタイム+最速でも、速いダミー方針の応答は次の判断点に間に合って実行される(遅延の待機が続かない)。"""
        h = Harness(self)
        h.start(max_ticks=200, mode="realtime", speed="max")
        self.assertTrue(h.submit("resume").ok)
        h.wait_state("finished")
        decided = [e.data["decided_by"] for e in h.log.entries() if e.kind == "decision"]
        self.assertGreaterEqual(len(decided), 40)                       # 決着が早ければ 200 tick より前に終わる
        late = [d for d in decided if d == "late_wait"]
        self.assertGreaterEqual(decided.count("agent"), len(decided) - 4, decided)   # 最初の判断点(応答がまだ無い)以外はほぼ実行
        self.assertLessEqual(len(late), 4)
        self.assertEqual(h.clock.now(), 0.0)                            # テスト用時計は進めない(壁時計で少しだけ待つ)


class InterventionTest(unittest.TestCase):
    def test_mode_operator_reservation_note_are_passed_and_logged(self):
        h = Harness(self)
        h.start()
        self.assertTrue(h.submit("mode", mode="realtime").ok)
        self.assertTrue(h.submit("operator", player=1, operator="human").ok)
        self.assertTrue(h.submit("reserve", player=0, action={"action": "spawn", "unit": "swordsman"}).ok)
        self.assertTrue(h.submit("cancel_reservation", player=0).ok)
        res = h.submit("note", player=0, text="前に出よう")
        self.assertTrue(res.ok)
        self.assertEqual(res.data["note_id"], 1)
        snap = h.runner.snapshot()
        self.assertEqual((snap["mode"], snap["operators"]), ("realtime", ["agent", "human"]))
        self.assertEqual(h.interventions(), ["mode", "operator", "reserve", "cancel_reservation", "note"])

    def test_bad_intervention_is_rejected_in_japanese(self):
        h = Harness(self)
        h.start()
        res = h.submit("cancel_reservation", player=0)
        self.assertEqual((res.ok, res.status), (False, 409))
        self.assertIn("予約", res.error)
        res = h.submit("mode", mode="fast")
        self.assertEqual((res.ok, res.status), (False, 400))
        res = h.submit("note", player=0, text="")
        self.assertEqual((res.ok, res.status), (False, 400))
        res = h.submit("reserve", player=0, action={"action": "fly"})
        self.assertEqual((res.ok, res.status), (False, 400))


if __name__ == "__main__":
    unittest.main()
