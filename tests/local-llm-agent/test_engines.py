"""4.1: 本物のエンジン2種(にゃんこ型・クラクラ型)と runner の実行時登録で LLM ボットを対戦させる(偽サーバー)。

要件 6.1–6.4。製品コード(エンジン・runner)は変えず、ボットをそのまま対戦関数に渡す。
"""
import socket
import unittest
import uuid

import helpers  # noqa: F401  (sys.path の設定)
from helpers import catalog_for
from fake_ollama import FakeOllama, reply

import battlecats_engine
import clash_engine
from arena_interface.validate import validate_replay
from arena_runner import builtin_bots
from arena_runner.builtin_bots import get_builtin, register_builtin

from llm_agent.bot import LlmBot
from llm_agent.settings import LlmSettings

ENGINES = {"battlecats": battlecats_engine, "clash": clash_engine}
# 各ゲームで形の正しい行動(資金が足りずエンジンが無効にすることもある)
REPLIES = {
    "battlecats": '{"action": "spawn", "unit": "swordsman"}',
    "clash": '{"action": "build", "building": "tower", "x": 3, "y": 2}',
}
SCENARIO = "short"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class CountingIdle:
    """常に待機し、判断の回数を数える相手。"""

    def __init__(self):
        self.calls = 0

    def decide(self, obs):
        self.calls += 1
        return {"action": "wait"}


class EngineTestCase(unittest.TestCase):
    def start_server(self, **kw):
        server = FakeOllama(**kw).start()
        self.addCleanup(server.stop)
        return server

    def settings(self, server, timeout_s=2.0):
        return LlmSettings(model="qwen3:4b", base_url=server.base_url, timeout_s=timeout_s)

    def play(self, game, bot, seat):
        opponent = CountingIdle()
        bots = (bot, opponent) if seat == 0 else (opponent, bot)
        result = ENGINES[game].run_match(bots, SCENARIO)
        return result, opponent

    def assert_finished_and_valid(self, result, game):
        replay = result.replay()
        self.assertEqual(validate_replay(replay), [])
        self.assertEqual(replay[-1]["type"], "summary")
        self.assertIsNone(result.stopped_by)
        self.assertEqual([e for e in result.events if e.get("event") == "bot_error"], [])

    def own_actions(self, result, seat):
        return [a for a in result.actions if a["player"] == seat]


class RealEngineTests(EngineTestCase):
    def test_both_games_both_seats_finish_with_records(self):
        for game in ENGINES:
            for seat in (0, 1):
                with self.subTest(game=game, seat=seat):
                    server = self.start_server(default=reply(REPLIES[game]))
                    bot = LlmBot(game, catalog_for(game, SCENARIO), self.settings(server), player=seat)
                    result, opponent = self.play(game, bot, seat)
                    self.assert_finished_and_valid(result, game)
                    own = self.own_actions(result, seat)
                    self.assertGreater(len(own), 0)
                    # 判断の記録の数 = 判断点の数(相手の判断の回数・自陣の行動の数と一致)
                    self.assertEqual(len(bot.decisions), len(own))
                    self.assertEqual(len(bot.decisions), opponent.calls)
                    self.assertEqual(len(server.chat_bodies()), len(own))
                    for rec, act in zip(bot.decisions, own):
                        self.assertEqual(rec.outcome, "ok")
                        self.assertEqual(rec.tick, act["tick"])
                        self.assertEqual(rec.action, act["action"])
                        # エンジンの結果(有効・無効と無効の理由)が記録に入る
                        self.assertEqual(rec.engine_valid, act["valid"])
                        self.assertEqual(rec.engine_reason, None if act["valid"] else act["reason"])

    def test_seat_is_taken_from_observation_without_player(self):
        server = self.start_server(default=reply(REPLIES["battlecats"]))
        bot = LlmBot("battlecats", catalog_for("battlecats", SCENARIO), self.settings(server))
        result, _ = self.play("battlecats", bot, 1)
        self.assert_finished_and_valid(result, "battlecats")
        self.assertTrue(all(r.engine_valid is not None for r in bot.decisions))

    def test_broken_replies_every_time_still_finish(self):
        for game in ENGINES:
            with self.subTest(game=game):
                server = self.start_server(default=reply("これは行動ではありません"))
                bot = LlmBot(game, catalog_for(game, SCENARIO), self.settings(server), player=0)
                result, _ = self.play(game, bot, 0)
                self.assert_finished_and_valid(result, game)
                own = self.own_actions(result, 0)
                self.assertEqual(len(bot.decisions), len(own))
                self.assertTrue(all(r.outcome == "malformed" and r.waited for r in bot.decisions))
                self.assertTrue(all(a["action"] == {"action": "wait"} for a in own))

    def test_timeouts_every_time_still_finish(self):
        for game in ENGINES:
            with self.subTest(game=game):
                server = self.start_server(default=reply(REPLIES[game], delay=1.0))
                bot = LlmBot(game, catalog_for(game, SCENARIO), self.settings(server, timeout_s=0.2), player=1)
                result, _ = self.play(game, bot, 1)
                self.assert_finished_and_valid(result, game)
                self.assertEqual(len(bot.decisions), len(self.own_actions(result, 1)))
                self.assertTrue(all(r.outcome == "timeout" and r.waited for r in bot.decisions))

    def test_unavailable_server_still_finish(self):
        settings = LlmSettings(model="qwen3:4b", base_url=f"http://127.0.0.1:{free_port()}", timeout_s=10.0)
        bot = LlmBot("clash", catalog_for("clash", SCENARIO), settings, player=0)
        result, _ = self.play("clash", bot, 0)
        self.assert_finished_and_valid(result, "clash")
        self.assertTrue(all(r.outcome == "unavailable" for r in bot.decisions))


class RunnerRegistrationTests(EngineTestCase):
    def register(self, game, factory):
        name = f"llm_test_{uuid.uuid4().hex[:8]}"
        ref = register_builtin(game, name, 1, factory)
        self.addCleanup(builtin_bots.BUILTIN[game].pop, name, None)
        return name, ref

    def test_registered_factory_builds_bots_that_play(self):
        for game in ENGINES:
            for seat in (0, 1):
                with self.subTest(game=game, seat=seat):
                    server = self.start_server(default=reply(REPLIES[game]))
                    factory = LlmBot.factory(game, catalog_for(game, SCENARIO), self.settings(server))
                    name, ref = self.register(game, factory)
                    self.assertEqual((ref.kind, ref.name, ref.version), ("builtin", name, 1))
                    bot = get_builtin(game, name).factory(7, seat)
                    self.assertIsInstance(bot, LlmBot)
                    self.assertEqual(bot.player, seat)
                    self.assertEqual(bot.on_failure, "wait")
                    result, _ = self.play(game, bot, seat)
                    self.assert_finished_and_valid(result, game)
                    self.assertEqual(len(bot.decisions), len(self.own_actions(result, seat)))
                    self.assertTrue(all(r.outcome == "ok" for r in bot.decisions))

    def test_factory_makes_a_fresh_bot_per_match(self):
        server = self.start_server(default=reply(REPLIES["battlecats"]))
        factory = LlmBot.factory("battlecats", catalog_for("battlecats", SCENARIO), self.settings(server))
        name, _ = self.register("battlecats", factory)
        make = get_builtin("battlecats", name).factory
        first, second = make(1, 0), make(1, 0)
        self.assertIsNot(first, second)
        self.play("battlecats", first, 0)
        self.assertEqual(second.decisions, [])


if __name__ == "__main__":
    unittest.main()
