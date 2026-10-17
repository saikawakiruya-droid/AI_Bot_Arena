"""7.1: 実際の Ollama サーバーを使うテスト(サーバーやモデルが無ければ理由を示して自動で飛ばす)。

要件 10.2。接続先は既定で http://127.0.0.1:11434(環境変数 LLM_AGENT_TEST_BASE_URL で変更可、このPCのみ)。
対象のモデルは環境変数 LLM_AGENT_TEST_MODEL、無ければ CANDIDATES のうちサーバーにある最初のもの。
短い試合(にゃんこ型の short シナリオ、20 tick)と、判断1回ごとの期限で、所要時間に上限をつける。
"""
import os
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import battlecats_obs, catalog_for

from llm_agent import LlmBot, LlmSettings, OllamaClient, OllamaError
from llm_agent.settings import DEFAULT_BASE_URL, local_url_problem

CANDIDATES = ("qwen3.5:4b", "qwen3.5:9b", "gemma4:e4b")
FIRST_TIMEOUT_S = 300.0   # 最初の判断(モデルの読み込みを含む)の期限
DECISION_TIMEOUT_S = 60.0  # 試合中の判断1回の期限


def find_target():
    """(接続先, モデル名, 飛ばす理由)。使えるときは理由が None。"""
    base_url = os.environ.get("LLM_AGENT_TEST_BASE_URL") or DEFAULT_BASE_URL
    problem = local_url_problem(base_url)
    if problem:
        return base_url, None, f"LLM_AGENT_TEST_BASE_URL が使えないため飛ばします: {problem}"
    try:
        available = OllamaClient(base_url).list_models()
    except OllamaError as e:
        return base_url, None, f"Ollama のサーバー({base_url})に接続できないため飛ばします: {e}"
    wanted = os.environ.get("LLM_AGENT_TEST_MODEL")
    if wanted:
        if wanted in available:
            return base_url, wanted, None
        return base_url, None, (f"環境変数 LLM_AGENT_TEST_MODEL のモデル {wanted} がサーバーに無いため飛ばします"
                                f"(ollama pull {wanted} で取得できます)")
    for name in CANDIDATES:
        if name in available:
            return base_url, name, None
    return base_url, None, (f"候補のモデル({', '.join(CANDIDATES)})がサーバーに無いため飛ばします"
                            f"(ollama pull {CANDIDATES[0]} などで取得するか、LLM_AGENT_TEST_MODEL で指定してください)")


class LiveOllamaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_url, cls.model, reason = find_target()
        if reason:
            raise unittest.SkipTest(reason)

    def settings(self, timeout_s):
        return LlmSettings(model=self.model, base_url=self.base_url, timeout_s=timeout_s)

    def test_1_one_battlecats_decision_is_valid_with_metrics(self):
        from arena_interface.validate import validate_action

        bot = LlmBot("battlecats", catalog_for("battlecats"), self.settings(FIRST_TIMEOUT_S),
                     player=0, on_failure="raise")
        action = bot.decide(battlecats_obs())
        self.assertEqual(validate_action(action, "battlecats"), [])
        rec = bot.decisions[-1]
        self.assertEqual(rec.outcome, "ok")
        self.assertGreater(rec.latency_ms, 0)
        self.assertGreater(rec.prompt_chars, 0)
        self.assertIsNotNone(rec.eval_tokens)
        self.assertIsNotNone(rec.eval_ms)

    def test_2_short_battlecats_match_finishes(self):
        import battlecats_engine
        from arena_interface.validate import validate_replay

        class Idle:
            def decide(self, obs):
                return {"action": "wait"}

        bot = LlmBot("battlecats", catalog_for("battlecats"), self.settings(DECISION_TIMEOUT_S), player=0)
        result = battlecats_engine.run_match((bot, Idle()), "short")
        replay = result.replay()
        self.assertEqual(validate_replay(replay), [])
        self.assertEqual(replay[-1]["type"], "summary")
        self.assertIsNone(result.stopped_by)
        self.assertGreater(len(bot.decisions), 0)
        self.assertGreater(bot.stats().outcome_counts["ok"], 0)


if __name__ == "__main__":
    unittest.main()
