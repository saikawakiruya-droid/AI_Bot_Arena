"""3.3: 判断の記録の集計(DecisionStats・summarize_decisions)。"""
import json
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import catalog_for, obs_for
from fake_ollama import FakeOllama, reply

from llm_agent.bot import OUTCOMES, DecisionRecord, LlmBot
from llm_agent.settings import LlmSettings
from llm_agent.stats import DecisionStats, summarize_decisions

WAIT = {"action": "wait"}
SPAWN = {"action": "spawn", "unit": "shield"}


def rec(outcome="ok", latency=100, action=None, waited=None, eval_tokens=None, eval_ms=None, prompt_tokens=None,
        engine_valid=None):
    action = action or (SPAWN if outcome == "ok" else WAIT)
    return DecisionRecord(tick=0, outcome=outcome, action=action,
                          waited=(action["action"] == "wait") if waited is None else waited, latency_ms=latency,
                          eval_tokens=eval_tokens, eval_ms=eval_ms, prompt_tokens=prompt_tokens,
                          engine_valid=engine_valid)


class SummaryTests(unittest.TestCase):
    def test_empty(self):
        s = summarize_decisions([])
        self.assertIsInstance(s, DecisionStats)
        self.assertEqual(s.decisions, 0)
        self.assertIsNone(s.latency_mean_ms)
        self.assertIsNone(s.latency_median_ms)
        self.assertIsNone(s.latency_max_ms)
        self.assertEqual(s.outcome_counts, {o: 0 for o in OUTCOMES})
        self.assertEqual((s.malformed_rate, s.failure_rate, s.wait_rate), (0.0, 0.0, 0.0))
        self.assertIsNone(s.engine_invalid_rate)
        self.assertIsNone(s.tokens_per_s)
        self.assertIsNone(s.mean_prompt_tokens)
        self.assertIsNone(s.mean_eval_tokens)

    def test_latency(self):
        s = summarize_decisions([rec(latency=v) for v in (100, 400, 200, 300)])
        self.assertEqual(s.decisions, 4)
        self.assertAlmostEqual(s.latency_mean_ms, 250.0)
        self.assertAlmostEqual(s.latency_median_ms, 250.0)
        self.assertEqual(s.latency_max_ms, 400)
        s = summarize_decisions([rec(latency=v) for v in (5, 1, 9)])
        self.assertAlmostEqual(s.latency_median_ms, 5.0)

    def test_outcome_counts_and_rates(self):
        records = [rec("ok"), rec("ok", action=WAIT), rec("malformed"), rec("malformed"), rec("timeout"),
                   rec("unavailable"), rec("ok"), rec("ok")]
        s = summarize_decisions(records)
        self.assertEqual(s.outcome_counts, {"ok": 4, "malformed": 2, "timeout": 1, "unavailable": 1,
                                            "server_error": 0})
        self.assertEqual(list(s.outcome_counts), list(OUTCOMES))
        self.assertAlmostEqual(s.malformed_rate, 2 / 8)
        self.assertAlmostEqual(s.failure_rate, 4 / 8)
        self.assertAlmostEqual(s.wait_rate, 5 / 8)    # 選んだ待機1 + 失敗の待機4

    def test_engine_invalid_rate_uses_notified_only(self):
        records = [rec(engine_valid=True), rec(engine_valid=False), rec(engine_valid=False), rec(engine_valid=True),
                   rec(engine_valid=None), rec(engine_valid=None)]
        self.assertAlmostEqual(summarize_decisions(records).engine_invalid_rate, 2 / 4)
        self.assertIsNone(summarize_decisions([rec(), rec()]).engine_invalid_rate)

    def test_tokens_per_s_uses_records_with_both(self):
        records = [rec(eval_tokens=20, eval_ms=200.0), rec(eval_tokens=40, eval_ms=600.0),
                   rec(eval_tokens=100, eval_ms=None), rec(eval_tokens=None, eval_ms=300.0), rec()]
        s = summarize_decisions(records)
        self.assertAlmostEqual(s.tokens_per_s, 60 / 800 * 1000)
        self.assertAlmostEqual(s.mean_eval_tokens, (20 + 40 + 100) / 3)
        self.assertIsNone(summarize_decisions([rec(eval_tokens=5, eval_ms=0.0)]).tokens_per_s)

    def test_mean_prompt_tokens(self):
        s = summarize_decisions([rec(prompt_tokens=100), rec(prompt_tokens=300), rec()])
        self.assertAlmostEqual(s.mean_prompt_tokens, 200.0)

    def test_accepts_iterables(self):
        s = summarize_decisions(rec(latency=v) for v in (1, 2, 3))
        self.assertEqual(s.decisions, 3)

    def test_to_dict(self):
        s = summarize_decisions([rec("ok", engine_valid=False, eval_tokens=10, eval_ms=100.0), rec("timeout")])
        d = s.to_dict()
        self.assertEqual(set(d), {"decisions", "latency_mean_ms", "latency_median_ms", "latency_max_ms",
                                  "outcome_counts", "malformed_rate", "failure_rate", "wait_rate",
                                  "engine_invalid_rate", "tokens_per_s", "mean_prompt_tokens", "mean_eval_tokens"})
        self.assertEqual(d["decisions"], 2)
        self.assertEqual(d["outcome_counts"]["timeout"], 1)
        json.dumps(d)   # JSON にできる
        d["outcome_counts"]["ok"] = 99
        self.assertEqual(s.outcome_counts["ok"], 1)   # 写しを返す


class BotStatsTests(unittest.TestCase):
    def test_bot_stats(self):
        server = FakeOllama(script=[reply('{"action": "spawn", "unit": "shield"}', eval_tokens=30, eval_ms=300.0),
                                    reply("壊れた応答")]).start()
        self.addCleanup(server.stop)
        bot = LlmBot("battlecats", catalog_for("battlecats"), LlmSettings(model="qwen3:4b", base_url=server.base_url))
        self.assertEqual(bot.stats().decisions, 0)
        bot.decide(obs_for("battlecats"))
        bot.decide(obs_for("battlecats"))
        s = bot.stats()
        self.assertIsInstance(s, DecisionStats)
        self.assertEqual(s.decisions, 2)
        self.assertEqual(s.outcome_counts["ok"], 1)
        self.assertEqual(s.outcome_counts["malformed"], 1)
        self.assertAlmostEqual(s.tokens_per_s, 100.0)
        self.assertEqual(s, summarize_decisions(bot.decisions))

    def test_public_name(self):
        import llm_agent
        self.assertIs(llm_agent.summarize_decisions, summarize_decisions)
        self.assertIn("summarize_decisions", llm_agent.__all__)


if __name__ == "__main__":
    unittest.main()
