"""6.1: live-arena の種類 ollama(設定の解釈・エージェントの組み立て・試合・失敗の表示)。偽の Ollama サーバーだけを使う。"""
import queue
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fake_ollama import FakeOllama, reply

import live_arena  # noqa: F401  (live-arena の読み込みパスの設定)
from live_arena import bootstrap
from live_arena.agents import make_agent
from live_arena.clock import FakeClock
from live_arena.config import AGENT_KINDS, AgentSpec, ConfigError, SideConfig, parse_match_config
from live_arena.games import get_live_game
from live_arena.logbook import LogBook
from live_arena.session import ArenaSession

from llm_agent import LlmBot, LlmDecisionError

WAIT = {"action": "wait"}
SPAWN = '{"action": "spawn", "unit": "swordsman"}'


def doc(agent0, agent1=None, **kw):
    base = {"game": "battlecats", "scenario": "basic", "seed": 1,
            "sides": [{"agent": agent0}, {"agent": agent1} if agent1 is not None else {}]}
    base.update(kw)
    return base


def first_agent(d):
    return parse_match_config(d).sides[0].agent


class ParseOllamaTests(unittest.TestCase):
    def test_kind_is_listed(self):
        self.assertEqual(AGENT_KINDS, ("policy", "http", "ollama"))

    def test_minimal_ollama_uses_defaults(self):
        a = first_agent(doc({"kind": "ollama", "model": "qwen3.5:4b"}))
        self.assertEqual(a, AgentSpec(kind="ollama", model="qwen3.5:4b", url=None, timeout_s=60.0))
        self.assertIsNone(a.name)

    def test_model_url_and_timeout_are_parsed(self):
        a = first_agent(doc({"kind": "ollama", "model": " gemma4:e4b ", "url": "http://localhost:11434",
                             "timeout_s": 30}))
        self.assertEqual(a, AgentSpec(kind="ollama", model="gemma4:e4b", url="http://localhost:11434", timeout_s=30.0))

    def assertConfigError(self, d, *parts):
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(d)
        msg = str(cm.exception)
        for p in parts:
            self.assertIn(p, msg)
        return msg

    def test_model_missing_empty_or_not_string(self):
        for agent in ({"kind": "ollama"}, {"kind": "ollama", "model": ""}, {"kind": "ollama", "model": "   "},
                      {"kind": "ollama", "model": 3}, {"kind": "ollama", "model": None},
                      {"kind": "ollama", "model": ["qwen3.5:4b"]}, {"kind": "ollama", "model": "m" * 201}):
            with self.subTest(agent=agent):
                self.assertConfigError(doc(agent), "ローカルLLMのモデル名を指定してください", "qwen3.5:4b")

    def test_url_must_be_this_pc(self):
        for url in ("http://192.168.0.5:11434", "http://example.com:11434", "https://127.0.0.1:11434",
                    "ftp://127.0.0.1/x", "", 11434):
            with self.subTest(url=url):
                msg = self.assertConfigError(doc({"kind": "ollama", "model": "qwen3.5:4b", "url": url}))
                self.assertTrue("ローカルLLM" in msg, msg)

    def test_timeout_must_be_positive_and_within_bot_range(self):
        for t in (0, -1, "60", True, 601):
            with self.subTest(timeout=t):
                self.assertConfigError(doc({"kind": "ollama", "model": "qwen3.5:4b", "timeout_s": t}), "応答の期限")

    def test_round_trip(self):
        for agent in ({"kind": "ollama", "model": "qwen3.5:4b"},
                      {"kind": "ollama", "model": "qwen3.5:9b", "url": "http://127.0.0.1:12345", "timeout_s": 5}):
            with self.subTest(agent=agent):
                cfg = parse_match_config(doc(agent, {"kind": "http", "url": "http://127.0.0.1:8765/decide"}))
                self.assertEqual(parse_match_config(cfg.to_dict()), cfg)

    def test_existing_kinds_unchanged(self):
        cfg = parse_match_config(doc({"kind": "policy", "name": "random"},
                                     {"kind": "http", "url": "http://127.0.0.1:8765/decide", "timeout_s": 3}))
        self.assertEqual(cfg.sides[0], SideConfig(agent=AgentSpec(kind="policy", name="random")))
        self.assertEqual(cfg.sides[1].agent, AgentSpec(kind="http", url="http://127.0.0.1:8765/decide", timeout_s=3.0))
        self.assertIsNone(cfg.sides[0].agent.model)
        self.assertIsNone(cfg.sides[1].agent.model)
        default = parse_match_config({"game": "battlecats"}).sides[0].agent
        self.assertEqual(default, AgentSpec(kind="policy", name="threshold", timeout_s=10.0))
        # 種類 policy・http に model を書いても無視される(結果は変わらない)
        self.assertEqual(first_agent(doc({"kind": "policy", "name": "random", "model": "x"})),
                         AgentSpec(kind="policy", name="random"))
        with self.assertRaises(ConfigError):
            parse_match_config(doc({"kind": "http", "url": "http://10.0.0.1/decide"}))


class MakeAgentTests(unittest.TestCase):
    def test_bootstrap_adds_llm_dir(self):
        self.assertIn("agent-loop/llm", bootstrap.NODE_DIRS)

    def test_make_agent_builds_raising_llm_bot_with_match_catalog(self):
        for game, engine in (("battlecats", "real"), ("clash", "real"), ("battlecats", "mock")):
            with self.subTest(game=game, engine=engine):
                live = get_live_game(game, engine)
                scenario = live.spec.make_scenario(live.spec.default_scenario, 1, None)
                spec = AgentSpec(kind="ollama", model="qwen3.5:4b", timeout_s=7.0)
                bot = make_agent(spec, live, scenario, 1)
                self.assertIsInstance(bot, LlmBot)
                self.assertEqual(bot.game, game)
                self.assertEqual(bot.player, 1)
                self.assertEqual(bot.on_failure, "raise")
                self.assertEqual(bot.catalog, live.spec.catalog(scenario))
                self.assertEqual(bot.settings.model, "qwen3.5:4b")
                self.assertEqual(bot.settings.timeout_s, 7.0)
                self.assertEqual(bot.settings.base_url, "http://127.0.0.1:11434")

    def test_make_agent_uses_given_url_and_game_spec(self):
        live = get_live_game("battlecats", "real")
        scenario = live.spec.make_scenario("basic", 1, None)
        bot = make_agent(AgentSpec(kind="ollama", model="m", url="http://localhost:9999"), live.spec, scenario, 0)
        self.assertEqual(bot.settings.base_url, "http://localhost:9999")


class OllamaMatchTests(unittest.TestCase):
    def setUp(self):
        self.server = FakeOllama(models=("qwen3.5:4b",)).start()
        self.addCleanup(self.server.stop)

    def run_match(self, engine="real", max_ticks=30):
        config = parse_match_config({
            "game": "battlecats", "engine": engine, "scenario": "basic", "seed": 1, "max_ticks": max_ticks,
            "mode": "sync",
            "sides": [{"agent": {"kind": "ollama", "model": "qwen3.5:4b", "url": self.server.base_url,
                                 "timeout_s": 5}},
                      {"agent": {"kind": "policy"}}]})
        inbox = queue.Queue()
        log = LogBook()
        session = ArenaSession(config, get_live_game("battlecats", engine), FakeClock(), log, inbox.put)
        self.addCleanup(session.close)
        while not session.finished():
            if session.at_decision_point() and not session.decision_open():
                session.open_decision_point(0.0)
            while session.decision_open() and not session.try_resolve(0.0):
                session.handle_reply(inbox.get(timeout=10), 0.0)
            session.advance_tick()
        result = session.finish()
        decisions = [e.data for e in log.entries() if e.kind == "decision" and e.player == 0]
        return session, result, decisions

    def test_sync_match_progresses_with_llm_actions(self):
        self.server.default = reply(SPAWN)
        session, result, decisions = self.run_match()
        self.assertIsNotNone(result)
        self.assertGreater(len(decisions), 0)
        self.assertTrue(all(d["decided_by"] == "agent" for d in decisions))
        self.assertEqual(decisions[0]["action"], {"action": "spawn", "unit": "swordsman"})
        self.assertEqual(len(self.server.chat_bodies()), len(decisions))
        self.assertEqual(self.server.chat_bodies()[0]["model"], "qwen3.5:4b")

    def test_llm_failure_becomes_error_wait_with_japanese_reason(self):
        self.server.push(reply(SPAWN), reply('{"oops": 1}'), reply(status=500, error="model crashed"))
        self.server.default = reply(SPAWN)
        session, result, decisions = self.run_match()
        self.assertEqual(decisions[0]["decided_by"], "agent")
        for d in decisions[1:3]:
            self.assertEqual(d["decided_by"], "error_wait")
            self.assertEqual(d["action"], WAIT)
            self.assertIn("エージェントでエラーが起きました(LlmDecisionError: ", d["error"])
            self.assertIn("ローカルLLM", d["error"])
        self.assertIn("行動の形ではありません", decisions[1]["error"])
        self.assertEqual(decisions[3]["decided_by"], "agent")   # 失敗しても試合は続く

    def test_bot_raises_llm_decision_error(self):
        self.server.default = reply("not json")
        live = get_live_game("battlecats", "real")
        scenario = live.spec.make_scenario("basic", 1, None)
        bot = make_agent(AgentSpec(kind="ollama", model="qwen3.5:4b", url=self.server.base_url, timeout_s=5.0),
                         live, scenario, 0)
        with self.assertRaises(LlmDecisionError):
            bot.decide(helpers.battlecats_obs())


if __name__ == "__main__":
    unittest.main()
