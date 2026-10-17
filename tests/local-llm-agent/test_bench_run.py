"""5.2: ベンチマークの事前の確認・モデルの読み込み・試合の順次実行(偽の Ollama サーバー・偽の時計)。"""
import socket
import unittest
from unittest import mock

import helpers  # noqa: F401  読み込みパスの設定
from fake_ollama import FakeOllama, reply

from llm_agent.bench import run as bench_run
from llm_agent.bench.plan import BenchConfig, PlannedMatch
from llm_agent.bench.run import (BenchResult, MatchOutcome, llm_result_of, preflight, run_benchmark, run_match,
                                 warm_up)
from llm_agent.bot import DecisionRecord
from llm_agent.ollama_client import OllamaClient, OllamaError
from llm_agent.settings import LlmSettings

WAIT_REPLY = reply('{"action": "wait"}', load_ms=1234.0)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def step_clock(step):
    t = {"now": -step}

    def clock():
        t["now"] += step
        return t["now"]
    return clock


class RunTestCase(unittest.TestCase):
    models = ("m1", "m2")

    def setUp(self):
        self.server = FakeOllama(models=self.models, default=WAIT_REPLY, version="0.99.0").start()
        self.addCleanup(self.server.stop)
        self.client = OllamaClient(self.server.base_url)

    def cfg(self, **kw):
        settings = kw.pop("settings", None) or LlmSettings(model="m1", timeout_s=2.0, base_url=self.server.base_url)
        base = {"models": self.models, "game": "battlecats", "scenarios": ("short",), "seeds": (1,),
                "opponents": ("preset:counter",), "settings": settings, "max_ticks": 10}
        base.update(kw)
        return BenchConfig(**base)


class PreflightTests(RunTestCase):
    def test_returns_server_version(self):
        self.assertEqual(preflight(self.cfg(), self.client), "0.99.0")

    def test_missing_model_is_japanese_error_with_list(self):
        with self.assertRaises(OllamaError) as cm:
            preflight(self.cfg(models=("m1", "nope:7b")), self.client)
        self.assertEqual(cm.exception.kind, "model_not_found")
        self.assertIn("nope:7b", str(cm.exception))
        self.assertIn("m1", str(cm.exception))
        self.assertIn("ollama pull", str(cm.exception))

    def test_no_server_is_japanese_error_before_matches(self):
        client = OllamaClient(f"http://127.0.0.1:{free_port()}")
        with self.assertRaises(OllamaError) as cm:
            run_benchmark(self.cfg(), client)
        self.assertEqual(cm.exception.kind, "unavailable")
        self.assertIn("ollama serve", str(cm.exception))

    def test_missing_model_stops_benchmark_before_any_chat(self):
        with self.assertRaises(OllamaError):
            run_benchmark(self.cfg(models=("m1", "nope")), self.client)
        self.assertEqual(self.server.chat_bodies(), [])


class WarmupTests(RunTestCase):
    def test_warm_up_once_per_model_and_not_in_records(self):
        progress = []
        result = run_benchmark(self.cfg(), self.client, on_progress=lambda o, i, n: progress.append((i, n)))
        self.assertIsInstance(result, BenchResult)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.planned, 4)
        self.assertEqual(len(result.outcomes), 4)
        self.assertEqual(progress, [(1, 4), (2, 4), (3, 4), (4, 4)])
        self.assertEqual(set(result.warmup), {"m1", "m2"})
        for w in result.warmup.values():
            self.assertIsInstance(w["wall_ms"], int)
            self.assertAlmostEqual(w["load_ms"], 1234.0)
        decisions = sum(len(o.decisions) for o in result.outcomes)
        bodies = self.server.chat_bodies()
        self.assertEqual(len(bodies), decisions + 2)   # 読み込みはモデルごとに1回だけ
        # 読み込みの問い合わせは、各モデルの最初の試合の前に、そのモデルで行う
        self.assertEqual(bodies[0]["model"], "m1")
        first_m2 = 1 + sum(len(o.decisions) for o in result.outcomes if o.planned.model == "m1")
        self.assertEqual(bodies[first_m2]["model"], "m2")
        self.assertEqual([b["model"] for b in bodies].count("m2"),
                         1 + sum(len(o.decisions) for o in result.outcomes if o.planned.model == "m2"))

    def test_warm_up_same_shape_as_first_decision(self):
        cfg = self.cfg(models=("m1",))
        info = warm_up("m1", cfg, self.client)
        self.assertIn("wall_ms", info)
        body = self.server.chat_bodies()[0]
        self.assertEqual(body["model"], "m1")
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
        self.assertIn("format", body)
        self.assertIs(body["think"], False)

    def test_warm_up_uses_load_timeout(self):
        settings = LlmSettings(model="m1", timeout_s=0.2, load_timeout_s=5.0, base_url=self.server.base_url)
        self.server.push(reply('{"action": "wait"}', delay=0.6))
        info = warm_up("m1", self.cfg(models=("m1",), settings=settings), self.client)
        self.assertGreaterEqual(info["wall_ms"], 500)

    def test_think_rejected_by_server_gives_guidance(self):
        settings = LlmSettings(model="m1", think=True, timeout_s=2.0, base_url=self.server.base_url)
        self.server.push(reply(status=400, error='"m1" does not support thinking'))
        with self.assertRaises(OllamaError) as cm:
            warm_up("m1", self.cfg(models=("m1",), settings=settings), self.client)
        msg = str(cm.exception)
        self.assertIn("思考", msg)
        self.assertIn("--think", msg)
        self.assertIn("does not support thinking", msg)
        self.assertEqual(len(self.server.chat_bodies()), 1)


class LoadFailureTests(RunTestCase):
    """読み込みに失敗したモデルは試合を飛ばして記録し、残りのモデルを続ける。"""

    def test_failed_model_is_skipped_and_others_continue(self):
        real = bench_run.warm_up

        def fake(model, cfg, client, scenario=None):
            if model == "m1":
                raise OllamaError("timeout", "ローカルLLMの応答が期限(300.0 秒)までに届きませんでした")
            return real(model, cfg, client, scenario)

        with mock.patch.object(bench_run, "warm_up", side_effect=fake):
            result = run_benchmark(self.cfg(), self.client)
        self.assertEqual(result.status, "completed")
        self.assertEqual(set(result.load_failures), {"m1"})
        self.assertIn("期限", result.load_failures["m1"])
        self.assertEqual([o.planned.model for o in result.outcomes], ["m2", "m2"])
        self.assertEqual(set(result.warmup), {"m2"})

    def test_later_model_failure_keeps_earlier_results(self):
        settings = LlmSettings(model="m1", think=True, timeout_s=2.0, base_url=self.server.base_url)
        real = bench_run.warm_up

        def fake(model, cfg, client, scenario=None):
            if model == "m2":
                self.server.push(reply(status=400, error='"m2" does not support thinking'))
            return real(model, cfg, client, scenario)

        with mock.patch.object(bench_run, "warm_up", side_effect=fake):
            result = run_benchmark(self.cfg(settings=settings), self.client)
        self.assertEqual([o.planned.model for o in result.outcomes], ["m1", "m1"])
        self.assertIn("--think", result.load_failures["m2"])

    def test_no_failures_is_empty(self):
        self.assertEqual(run_benchmark(self.cfg(models=("m1",)), self.client).load_failures, {})


class MatchTests(RunTestCase):
    def test_match_outcome_fields(self):
        pm = PlannedMatch(0, "m1", "short", 3, "preset:counter", 1)
        out = run_match(pm, self.cfg(), self.client)
        self.assertIsInstance(out, MatchOutcome)
        self.assertIs(out.planned, pm)
        self.assertIn(out.llm_result, ("win", "loss", "draw"))
        self.assertEqual(out.ticks, 10)                    # max_ticks の差し替え
        self.assertEqual(out.end_reason, "max_ticks")
        self.assertGreaterEqual(out.wall_s, 0.0)
        self.assertIsNone(out.error)
        self.assertTrue(out.decisions)
        self.assertTrue(all(isinstance(d, DecisionRecord) for d in out.decisions))
        self.assertEqual(out.llm_result, llm_result_of(out.winner, 1))

    def test_llm_bot_sits_in_planned_seat(self):
        created = []
        real_bot = bench_run.LlmBot

        def spy(*a, **kw):
            bot = real_bot(*a, **kw)
            created.append(bot)
            return bot

        with mock.patch.object(bench_run, "LlmBot", side_effect=spy):
            run_match(PlannedMatch(0, "m2", "short", 3, "preset:counter", 1), self.cfg(), self.client)
        self.assertEqual(created[0].player, 1)
        self.assertEqual(created[0].on_failure, "wait")
        self.assertEqual(created[0].settings.model, "m2")
        self.assertEqual(created[0].catalog["max_ticks"], 10)

    def test_llm_result_from_winner_and_seat(self):
        self.assertEqual(llm_result_of(None, 0), "draw")
        self.assertEqual(llm_result_of(0, 0), "win")
        self.assertEqual(llm_result_of(1, 0), "loss")
        self.assertEqual(llm_result_of(1, 1), "win")
        self.assertEqual(llm_result_of(0, 1), "loss")

    def test_clash_match_runs(self):
        cfg = self.cfg(game="clash", opponents=("preset:balanced",), models=("m1",))
        out = run_match(PlannedMatch(0, "m1", "short", 1, "preset:balanced", 0), cfg, self.client)
        self.assertIsNone(out.error)
        self.assertEqual(out.ticks, 10)

    def test_engine_exception_is_error_and_next_match_continues(self):
        real = bench_run.resolve_opponent
        calls = {"n": 0}

        class Exploding:
            def decide(self, obs):
                return {"action": "wait"}

            def on_action_result(self, result):
                raise RuntimeError("boom" * 100)

        def fake_resolve(game, name, catalog, seed, seat):
            calls["n"] += 1
            return Exploding() if calls["n"] == 1 else real(game, name, catalog, seed, seat)

        with mock.patch.object(bench_run, "resolve_opponent", side_effect=fake_resolve):
            result = run_benchmark(self.cfg(models=("m1",)), self.client)
        self.assertEqual(result.status, "completed")
        first, second = result.outcomes
        self.assertEqual(first.llm_result, "error")
        self.assertIsNone(first.winner)
        self.assertIsNone(first.ticks)
        self.assertIn("RuntimeError", first.error)
        self.assertLessEqual(len(first.error), 200)
        self.assertNotEqual(second.llm_result, "error")
        self.assertIsNone(second.error)


class LimitAndInterruptTests(RunTestCase):
    def test_time_limit_truncates_without_starting_rest(self):
        result = run_benchmark(self.cfg(max_seconds=250.0), self.client, clock=step_clock(100.0))
        self.assertEqual(result.status, "truncated")
        self.assertEqual(result.planned, 4)
        self.assertEqual(len(result.outcomes), 2)

    def test_interrupt_returns_results_so_far(self):
        def progress(outcome, i, n):
            if i == 1:
                raise KeyboardInterrupt
        result = run_benchmark(self.cfg(), self.client, on_progress=progress)
        self.assertEqual(result.status, "interrupted")
        self.assertEqual(len(result.outcomes), 1)
        self.assertTrue(result.started_at)
        self.assertTrue(result.finished_at)

    def test_interrupt_during_match(self):
        with mock.patch.object(bench_run, "run_match", side_effect=KeyboardInterrupt):
            result = run_benchmark(self.cfg(), self.client)
        self.assertEqual(result.status, "interrupted")
        self.assertEqual(result.outcomes, [])
        self.assertEqual(result.server_version, "0.99.0")


if __name__ == "__main__":
    unittest.main()
