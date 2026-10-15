"""AgentWorker / make_agent(エージェントの非同期呼び出し)のテスト。"""
import json
import queue
import threading
import unittest

import helpers
from helpers import WAIT, GatedAgent
from agent_mock import AgentMock, FixedPolicy, serve
from arena_interface.http_client import HttpBot
from live_arena.agents import AgentReply, AgentWorker, make_agent
from live_arena.clock import FakeClock
from live_arena.config import AgentSpec
from play_console.games import get_game

SPAWN = {"action": "spawn", "unit": "swordsman"}


def sample_obs():
    path = helpers.ROOT / "arena-interface" / "samples" / "observation_battlecats.json"
    return json.loads(path.read_text(encoding="utf-8"))


class Collector:
    def __init__(self):
        self.q = queue.Queue()
        self.threads = []

    def __call__(self, reply):
        self.threads.append(threading.current_thread())
        self.q.put(reply)

    def get(self, timeout=5.0):
        return self.q.get(timeout=timeout)


class ClockedAgent:
    """decide の中で時計を進め、所要時間を作るエージェント。"""

    def __init__(self, clock, seconds, action=SPAWN):
        self.clock, self.seconds, self.action = clock, seconds, action

    def decide(self, obs):
        self.clock.advance(self.seconds)
        return self.action


class AgentWorkerTests(unittest.TestCase):
    def make(self, agent, player=0, clock=None):
        out = Collector()
        worker = AgentWorker(player, agent, clock or FakeClock(), out)
        self.addCleanup(worker.close)
        return worker, out

    def test_submit_does_not_block_and_runs_on_other_thread(self):
        agent = GatedAgent()
        worker, out = self.make(agent, player=1)
        worker.submit("t0p1", {"tick": 0})          # 応答はまだ解放していない → 戻ってくる
        self.assertTrue(agent.wait_called(1))
        self.assertTrue(worker.busy())
        self.assertTrue(out.q.empty())
        agent.release(SPAWN)
        reply = out.get()
        self.assertIsInstance(reply, AgentReply)
        self.assertEqual((reply.player, reply.request_id, reply.action, reply.error), (1, "t0p1", SPAWN, None))
        self.assertIsNot(out.threads[0], threading.current_thread())
        self.assertEqual(agent.calls, [{"tick": 0}])

    def test_latency_is_measured_with_clock(self):
        clock = FakeClock()
        worker, out = self.make(ClockedAgent(clock, 0.25), clock=clock)
        worker.submit("t5p0", {"tick": 5})
        reply = out.get()
        self.assertEqual(reply.latency_ms, 250)
        self.assertEqual(reply.action, SPAWN)

    def test_exception_is_delivered_not_raised(self):
        agent = GatedAgent()
        worker, out = self.make(agent)
        worker.submit("t0p0", {"tick": 0})
        agent.release(error=RuntimeError("boom"))
        reply = out.get()
        self.assertIsNone(reply.action)
        self.assertIsInstance(reply.error, RuntimeError)
        self.assertEqual(str(reply.error), "boom")
        self.assertIsInstance(reply.latency_ms, int)
        # 例外の後も次の依頼を処理できる
        worker.submit("t5p0", {"tick": 5})
        agent.release(WAIT)
        self.assertEqual(out.get().action, WAIT)

    def test_malformed_action_is_passed_through(self):
        agent = GatedAgent()
        worker, out = self.make(agent)
        worker.submit("t0p0", {"tick": 0})
        agent.release("not-an-action")
        reply = out.get()
        self.assertEqual(reply.action, "not-an-action")
        self.assertIsNone(reply.error)

    def test_requests_are_processed_in_order(self):
        agent = GatedAgent()
        worker, out = self.make(agent)
        for t in (0, 5, 10):
            worker.submit(f"t{t}p0", {"tick": t})
        self.assertTrue(agent.wait_called(1))
        self.assertEqual(len(agent.calls), 1)       # 同時に呼ぶのは1件だけ
        for _ in range(3):
            agent.release(WAIT)
        ids = [out.get().request_id for _ in range(3)]
        self.assertEqual(ids, ["t0p0", "t5p0", "t10p0"])
        self.assertEqual([c["tick"] for c in agent.calls], [0, 5, 10])

    def test_busy_false_after_reply(self):
        agent = GatedAgent()
        worker, out = self.make(agent)
        self.assertFalse(worker.busy())
        worker.submit("t0p0", {"tick": 0})
        self.assertTrue(worker.busy())
        agent.release(WAIT)
        out.get()
        for _ in range(100):  # on_reply の直後に busy が下りる
            if not worker.busy():
                break
            threading.Event().wait(0.01)
        self.assertFalse(worker.busy())

    def test_close_rejects_new_requests(self):
        worker, _ = self.make(AgentMock(FixedPolicy(WAIT)))
        worker.close()
        with self.assertRaises(RuntimeError):
            worker.submit("t0p0", {"tick": 0})

    def test_callback_error_does_not_kill_worker(self):
        got = queue.Queue()
        calls = {"n": 0}

        def on_reply(reply):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ValueError("callback failed")
            got.put(reply)

        worker = AgentWorker(0, AgentMock(FixedPolicy(WAIT)), FakeClock(), on_reply)
        self.addCleanup(worker.close)
        worker.submit("t0p0", {"tick": 0})
        worker.submit("t5p0", {"tick": 5})
        self.assertEqual(got.get(timeout=5).request_id, "t5p0")


class MakeAgentTests(unittest.TestCase):
    def test_policy_agent(self):
        game = get_game("battlecats")
        scenario = game.make_scenario("basic")
        agent = make_agent(AgentSpec(kind="policy", name="spawn"), game, scenario, 0)
        self.assertIsInstance(agent, AgentMock)
        self.assertEqual(agent.decide(sample_obs()), SPAWN)

    def test_policy_agent_accepts_live_game_wrapper(self):
        class LiveGameLike:  # games.py の LiveGame と同じく spec を持つもの
            spec = get_game("battlecats")
        scenario = LiveGameLike.spec.make_scenario("basic")
        agent = make_agent(AgentSpec(kind="policy", name="wait"), LiveGameLike(), scenario, 1)
        self.assertEqual(agent.decide(sample_obs()), WAIT)

    def test_unknown_policy_is_japanese_error(self):
        game = get_game("battlecats")
        with self.assertRaises(ValueError) as cm:
            make_agent(AgentSpec(kind="policy", name="nope"), game, game.make_scenario("basic"), 0)
        self.assertIn("選べる値", str(cm.exception))

    def test_http_agent_through_worker(self):
        server, url = serve(AgentMock(FixedPolicy(SPAWN)), "battlecats")
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        game = get_game("battlecats")
        agent = make_agent(AgentSpec(kind="http", url=url, timeout_s=3.0), game, game.make_scenario("basic"), 0)
        self.assertIsInstance(agent, HttpBot)
        self.assertEqual(agent.timeout, 3.0)
        out = Collector()
        worker = AgentWorker(0, agent, FakeClock(), out)
        self.addCleanup(worker.close)
        worker.submit("t0p0", sample_obs())
        reply = out.get()
        self.assertEqual((reply.action, reply.error), (SPAWN, None))

    def test_http_agent_error_is_delivered(self):
        bad = AgentMock(FixedPolicy(SPAWN))
        bad.decide = lambda obs: (_ for _ in ()).throw(RuntimeError("down"))
        server, url = serve(bad, "battlecats")
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        game = get_game("battlecats")
        agent = make_agent(AgentSpec(kind="http", url=url), game, game.make_scenario("basic"), 0)
        out = Collector()
        worker = AgentWorker(0, agent, FakeClock(), out)
        self.addCleanup(worker.close)
        worker.submit("t0p0", sample_obs())
        reply = out.get()
        self.assertIsNone(reply.action)
        self.assertIsNotNone(reply.error)


if __name__ == "__main__":
    unittest.main()
