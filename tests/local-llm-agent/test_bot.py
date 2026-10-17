"""3.1: LLM ボットの判断と判断の記録(偽の Ollama サーバーだけを使う)。"""
import socket
import unittest

import helpers
from helpers import catalog_for, obs_for
from fake_ollama import FakeOllama, reply

from llm_agent.bot import DecisionRecord, LlmBot
from llm_agent.ollama_client import OllamaClient
from llm_agent.prompts import build_system
from llm_agent.schemas import action_schema
from llm_agent.settings import LlmSettings

WAIT = {"action": "wait"}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class BotTestCase(unittest.TestCase):
    game = "battlecats"

    def setUp(self):
        self.server = FakeOllama().start()
        self.addCleanup(self.server.stop)

    def make_bot(self, game=None, **settings):
        game = game or self.game
        kw = {"model": "qwen3:4b", "timeout_s": 2.0}
        kw.update(settings)
        st = LlmSettings(base_url=self.server.base_url, **kw)
        return LlmBot(game, catalog_for(game), st)


class SuccessTests(BotTestCase):
    def test_returns_normalized_action_and_record(self):
        self.server.push(reply('{"action": "spawn", "unit": "shield"}', thinking=None, prompt_tokens=321,
                               eval_tokens=12, prompt_eval_ms=40.0, eval_ms=150.0, load_ms=7.5))
        bot = self.make_bot()
        action = bot.decide(obs_for("battlecats", tick=9))
        self.assertEqual(action, {"action": "spawn", "unit": "shield"})
        self.assertEqual(len(bot.decisions), 1)
        rec = bot.decisions[0]
        self.assertIsInstance(rec, DecisionRecord)
        self.assertEqual(rec.tick, 9)
        self.assertEqual(rec.outcome, "ok")
        self.assertEqual(rec.action, action)
        self.assertFalse(rec.waited)
        self.assertIsNone(rec.detail)
        self.assertIsInstance(rec.latency_ms, int)
        self.assertGreaterEqual(rec.latency_ms, 0)
        self.assertEqual(rec.prompt_tokens, 321)
        self.assertEqual(rec.eval_tokens, 12)
        self.assertAlmostEqual(rec.prompt_eval_ms, 40.0)
        self.assertAlmostEqual(rec.eval_ms, 150.0)
        self.assertAlmostEqual(rec.load_ms, 7.5)
        self.assertEqual(rec.thinking_chars, 0)
        self.assertGreater(rec.prompt_chars, 0)
        self.assertIsNone(rec.engine_valid)
        self.assertIsNone(rec.engine_reason)

    def test_drops_extra_fields(self):
        self.server.push(reply('{"action": "upgrade_income", "unit": "shield"}'))
        bot = self.make_bot()
        self.assertEqual(bot.decide(obs_for("battlecats")), {"action": "upgrade_income"})

    def test_chosen_wait_is_ok_and_waited(self):
        self.server.push(reply('{"action": "wait", "unit": "shield"}'))
        bot = self.make_bot()
        self.assertEqual(bot.decide(obs_for("battlecats")), WAIT)
        rec = bot.decisions[0]
        self.assertEqual(rec.outcome, "ok")
        self.assertTrue(rec.waited)

    def test_state_dependent_action_is_passed_through(self):
        # 資金 0 でも形が正しければそのまま返す(有効・無効はエンジンが判定する)
        self.server.push(reply('{"action": "spawn", "unit": "shield"}'))
        bot = self.make_bot()
        self.assertEqual(bot.decide(obs_for("battlecats", money=0)), {"action": "spawn", "unit": "shield"})

    def test_clash(self):
        self.server.push(reply('{"action": "build", "building": "mine", "unit": "soldier", "x": 2, "y": 3,'
                               ' "building_id": 0}'))
        bot = self.make_bot(game="clash")
        action = bot.decide(obs_for("clash"))
        self.assertEqual(action, {"action": "build", "building": "mine", "x": 2, "y": 3})

    def test_name_defaults_to_model(self):
        self.assertEqual(self.make_bot().name, "llm:qwen3:4b")

    def test_reason_text_is_recorded_when_with_reason(self):
        self.server.push(reply('{"reason": "' + "あ" * 100 + '", "action": "wait", "unit": "shield"}'))
        bot = self.make_bot(with_reason=True)
        self.assertEqual(bot.decide(obs_for("battlecats")), WAIT)
        self.assertEqual(bot.decisions[0].reason_text, "あ" * 80)

    def test_record_to_dict(self):
        self.server.push(reply('{"action": "wait", "unit": "shield"}'))
        bot = self.make_bot()
        bot.decide(obs_for("battlecats"))
        d = bot.decisions[0].to_dict()
        for key in ("tick", "outcome", "action", "waited", "latency_ms", "detail", "reason_text", "prompt_chars",
                    "prompt_tokens", "eval_tokens", "prompt_eval_ms", "eval_ms", "load_ms", "thinking_chars",
                    "engine_valid", "engine_reason"):
            self.assertIn(key, d)
        self.assertEqual(d["outcome"], "ok")
        d["action"]["action"] = "spawn"
        self.assertEqual(bot.decisions[0].action, WAIT)   # 写しを返す


class RequestTests(BotTestCase):
    def test_request_uses_schema_options_and_model(self):
        self.server.push(reply('{"action": "wait", "unit": "shield"}'))
        bot = self.make_bot(temperature=0.5, num_ctx=4096, keep_alive="5m")
        bot.decide(obs_for("battlecats"))
        body = self.server.chat_bodies()[0]
        self.assertEqual(body["model"], "qwen3:4b")
        self.assertEqual(body["format"], action_schema("battlecats", False))
        self.assertEqual(body["options"], {"temperature": 0.5, "num_predict": 256, "num_ctx": 4096})
        self.assertEqual(body["keep_alive"], "5m")
        self.assertIs(body["stream"], False)

    def test_same_system_each_time_and_no_history(self):
        answers = ['{"action": "spawn", "unit": "shield"}', '{"action": "upgrade_income", "unit": "shield"}',
                   '{"action": "wait", "unit": "shield"}']
        self.server.push(*(reply(a) for a in answers))
        bot = self.make_bot()
        for t in (1, 2, 3):
            bot.decide(obs_for("battlecats", tick=t))
        bodies = self.server.chat_bodies()
        self.assertEqual(len(bodies), 3)
        expected_system = build_system("battlecats", catalog_for("battlecats"), 0, False)
        for b in bodies:
            msgs = b["messages"]
            self.assertEqual([m["role"] for m in msgs], ["system", "user"])
            self.assertEqual(msgs[0]["content"], expected_system)
        for b in bodies[1:]:
            text = "".join(m["content"] for m in b["messages"])
            for a in answers:
                self.assertNotIn(a, text)   # 以前の応答の文字列を含まない

    def test_user_message_shows_max_ticks_and_seat(self):
        self.server.push(reply('{"action": "wait", "unit": "shield"}'))
        bot = self.make_bot()
        bot.decide(obs_for("battlecats", tick=4, player=1))
        msgs = self.server.chat_bodies()[0]["messages"]
        cat = catalog_for("battlecats")
        self.assertIn(f"tick 4/{cat['max_ticks']}", msgs[1]["content"])
        self.assertEqual(msgs[0]["content"], build_system("battlecats", cat, 1, False))

    def test_prompt_chars_is_message_length(self):
        self.server.push(reply('{"action": "wait", "unit": "shield"}'))
        bot = self.make_bot()
        bot.decide(obs_for("battlecats"))
        msgs = self.server.chat_bodies()[0]["messages"]
        self.assertEqual(bot.decisions[0].prompt_chars, sum(len(m["content"]) for m in msgs))

    def test_think_setting_three_ways(self):
        for think, max_tokens in ((True, 2048), (False, 256), (None, 256)):
            with self.subTest(think=think):
                server = FakeOllama(script=[reply('{"action": "wait", "unit": "shield"}', thinking="考え中です")]).start()
                self.addCleanup(server.stop)
                bot = LlmBot("battlecats", catalog_for("battlecats"),
                             LlmSettings(model="qwen3:4b", think=think, base_url=server.base_url))
                bot.decide(obs_for("battlecats"))
                body = server.chat_bodies()[0]
                if think is None:
                    self.assertNotIn("think", body)
                else:
                    self.assertIs(body["think"], think)
                self.assertEqual(body["options"]["num_predict"], max_tokens)
                self.assertEqual(bot.decisions[0].thinking_chars, len("考え中です"))

    def test_with_reason_schema(self):
        self.server.push(reply('{"reason": "x", "action": "wait", "unit": "shield"}'))
        bot = self.make_bot(with_reason=True)
        bot.decide(obs_for("battlecats"))
        body = self.server.chat_bodies()[0]
        self.assertEqual(body["format"], action_schema("battlecats", True))
        self.assertEqual(body["messages"][0]["content"],
                         build_system("battlecats", catalog_for("battlecats"), 0, True))

    def test_explicit_client_is_used(self):
        self.server.push(reply('{"action": "wait", "unit": "shield"}'))
        st = LlmSettings(model="qwen3:4b", base_url=f"http://127.0.0.1:{free_port()}")
        bot = LlmBot("battlecats", catalog_for("battlecats"), st, client=OllamaClient(self.server.base_url))
        self.assertEqual(bot.decide(obs_for("battlecats")), WAIT)
        self.assertEqual(len(self.server.chat_bodies()), 1)


class FailureTests(BotTestCase):
    def assert_failure(self, bot, outcome, *words):
        action = bot.decide(obs_for("battlecats", tick=7))    # 例外を外に出さない
        self.assertEqual(action, WAIT)
        rec = bot.decisions[-1]
        self.assertEqual(rec.tick, 7)
        self.assertEqual(rec.outcome, outcome)
        self.assertEqual(rec.action, WAIT)
        self.assertTrue(rec.waited)
        self.assertIsInstance(rec.detail, str)
        self.assertLessEqual(len(rec.detail), 200)
        self.assertRegex(rec.detail, r"[ぁ-んァ-ヶ一-龠]")    # 日本語
        for w in words:
            self.assertIn(w, rec.detail)
        return rec

    def test_not_json(self):
        self.server.push(reply("こんにちは"))
        self.assert_failure(self.make_bot(), "malformed", "行動の形ではありません")

    def test_unknown_action(self):
        self.server.push(reply('{"action": "fly", "unit": "shield"}'))
        self.assert_failure(self.make_bot(), "malformed", "fly")

    def test_wrong_type(self):
        self.server.push(reply('{"action": "spawn", "unit": 3}'))
        self.assert_failure(self.make_bot(), "malformed")

    def test_bad_response_body_is_malformed(self):
        self.server.push(reply(raw=b"{not json"))
        self.assert_failure(self.make_bot(), "malformed")

    def test_timeout(self):
        self.server.push(reply('{"action": "wait", "unit": "shield"}', delay=1.5))
        rec = self.assert_failure(self.make_bot(timeout_s=0.3), "timeout")
        self.assertIsNone(rec.eval_tokens)

    def test_server_error(self):
        self.server.push(reply(status=500, error="boom"))
        self.assert_failure(self.make_bot(), "server_error")

    def test_model_not_found_is_server_error(self):
        self.server.push(reply(status=404, error="model 'qwen3:4b' not found"))
        self.assert_failure(self.make_bot(), "server_error")

    def test_unavailable(self):
        # Windows では接続拒否までに約2秒かかるため、期限を長めにする
        st = LlmSettings(model="qwen3:4b", timeout_s=10.0, base_url=f"http://127.0.0.1:{free_port()}")
        bot = LlmBot("battlecats", catalog_for("battlecats"), st)
        self.assert_failure(bot, "unavailable", "ollama serve")

    def test_disconnect(self):
        self.server.push(reply(disconnect=True))
        self.assert_failure(self.make_bot(), "unavailable")

    def test_failure_keeps_metrics_from_successful_chat(self):
        # 応答は届いたが行動の形でない: 計測値は残す
        self.server.push(reply("[1, 2]", eval_tokens=5, eval_ms=10.0))
        rec = self.assert_failure(self.make_bot(), "malformed")
        self.assertEqual(rec.eval_tokens, 5)
        self.assertAlmostEqual(rec.eval_ms, 10.0)

    def test_continues_after_failure(self):
        self.server.push(reply("x"), reply('{"action": "spawn", "unit": "shield"}'))
        bot = self.make_bot()
        self.assertEqual(bot.decide(obs_for("battlecats")), WAIT)
        self.assertEqual(bot.decide(obs_for("battlecats")), {"action": "spawn", "unit": "shield"})
        self.assertEqual([r.outcome for r in bot.decisions], ["malformed", "ok"])


class ConstructionTests(unittest.TestCase):
    def test_unknown_game_is_rejected(self):
        with self.assertRaises(ValueError):
            LlmBot("chess", {}, LlmSettings(model="m"))

    def test_unknown_on_failure_is_rejected(self):
        with self.assertRaises(ValueError):
            LlmBot("battlecats", catalog_for("battlecats"), LlmSettings(model="m"), on_failure="ignore")

    def test_does_not_import_runner_or_engines(self):
        import subprocess
        import sys
        from helpers import LLM_DIR, ROOT
        paths = [str(LLM_DIR)] + [str(ROOT / d) for d in helpers.NODE_DIRS]
        code = ("import sys; sys.path[:0] = sys.argv[1:]; import llm_agent.bot;"
                "bad = [m for m in ('arena_runner', 'battlecats_engine', 'clash_engine') if m in sys.modules];"
                "print('loaded=' + ','.join(bad))")
        r = subprocess.run([sys.executable, "-c", code, *paths], capture_output=True, text=True,
                           encoding="utf-8", cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "loaded=")


if __name__ == "__main__":
    unittest.main()
