"""3.2: ボットのフック(on_events・on_action_result)・例外で知らせる動作・runner 向けの作り方。"""
import socket
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import catalog_for, obs_for
from fake_ollama import FakeOllama, reply

from llm_agent.bot import LlmBot, LlmDecisionError
from llm_agent.digest import digest_event
from llm_agent.settings import LlmSettings

OK = '{"action": "spawn", "unit": "shield"}'
WAIT = {"action": "wait"}


def spawn_event(tick, player, unit="swordsman", uid=1):
    return {"tick": tick, "event": "spawn", "player": player, "unit": unit, "id": uid}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class HookTestCase(unittest.TestCase):
    def setUp(self):
        self.server = FakeOllama(default=reply(OK)).start()
        self.addCleanup(self.server.stop)

    def make_bot(self, player=None, on_failure="wait", **settings):
        kw = {"model": "qwen3:4b", "timeout_s": 2.0}
        kw.update(settings)
        return LlmBot("battlecats", catalog_for("battlecats"), LlmSettings(base_url=self.server.base_url, **kw),
                      player=player, on_failure=on_failure)

    def last_user(self):
        return self.server.chat_bodies()[-1]["messages"][1]["content"]


class EventTests(HookTestCase):
    def test_events_appear_from_own_view(self):
        bot = self.make_bot()
        bot.on_events([spawn_event(1, 0, uid=1), spawn_event(2, 1, unit="archer", uid=2),
                       {"tick": 2, "event": "match_end", "winner": 0}])
        bot.decide(obs_for("battlecats", player=0))
        text = self.last_user()
        self.assertIn(digest_event(spawn_event(1, 0, uid=1), "battlecats", 0), text)
        self.assertIn(digest_event(spawn_event(2, 1, unit="archer", uid=2), "battlecats", 0), text)
        self.assertIn("味方が", text)
        self.assertIn("敵が", text)
        self.assertNotIn("省略", text)

    def test_seat_one_swaps_sides(self):
        bot = self.make_bot()
        ev = spawn_event(1, 0)
        bot.on_events([ev])
        bot.decide(obs_for("battlecats", player=1))
        self.assertIn(digest_event(ev, "battlecats", 1), self.last_user())
        self.assertIn("敵が剣士", digest_event(ev, "battlecats", 1))

    def test_keeps_newest_up_to_limit_and_counts_overflow(self):
        bot = self.make_bot(recent_events=3)
        events = [spawn_event(t, 1, uid=t) for t in range(1, 8)]   # 7件
        bot.on_events(events)
        bot.decide(obs_for("battlecats"))
        text = self.last_user()
        for ev in events[-3:]:
            self.assertIn(digest_event(ev, "battlecats", 0), text)
        for ev in events[:4]:
            self.assertNotIn(digest_event(ev, "battlecats", 0) + "\n", text + "\n")
        self.assertIn("(ほか 4 件は省略)", text)

    def test_overflow_counts_only_events_never_shown(self):
        bot = self.make_bot(recent_events=3)
        bot.on_events([spawn_event(t, 1, uid=t) for t in range(1, 6)])    # 2件あふれる
        bot.decide(obs_for("battlecats"))
        self.assertIn("(ほか 2 件は省略)", self.last_user())
        bot.on_events([spawn_event(10, 1, uid=10)])     # 見せ済みが1件押し出されるだけ
        bot.decide(obs_for("battlecats"))
        text = self.last_user()
        self.assertNotIn("省略", text)
        self.assertIn(digest_event(spawn_event(10, 1, uid=10), "battlecats", 0), text)

    def test_zero_limit_keeps_nothing(self):
        bot = self.make_bot(recent_events=0)
        bot.on_events([spawn_event(t, 1, uid=t) for t in range(1, 6)])
        bot.decide(obs_for("battlecats"))
        text = self.last_user()
        self.assertIn("直近の出来事: なし", text)
        self.assertNotIn("省略", text)

    def test_events_before_player_known_use_observed_seat(self):
        bot = self.make_bot(player=None)
        ev = spawn_event(1, 1, unit="archer")
        bot.on_events([ev])
        bot.decide(obs_for("battlecats", player=1))
        self.assertIn(digest_event(ev, "battlecats", 1), self.last_user())

    def test_action_result_events_are_included(self):
        bot = self.make_bot(player=0)
        bot.decide(obs_for("battlecats"))
        ev = spawn_event(3, 0, unit="shield", uid=5)
        bot.on_action_result({"tick": 3, "player": 0, "action": {"action": "spawn", "unit": "shield"},
                              "valid": True, "reason": None, "events": [ev]})
        bot.decide(obs_for("battlecats"))
        self.assertIn(digest_event(ev, "battlecats", 0), self.last_user())


class ActionResultTests(HookTestCase):
    def result(self, player=0, valid=False, reason="insufficient_money"):
        return {"tick": 3, "player": player, "action": {"action": "spawn", "unit": "shield"}, "valid": valid,
                "reason": reason, "money_before": 0, "money_after": 0, "events": [], "action_seq": 0}

    def test_own_result_is_written_to_last_record_and_next_prompt(self):
        bot = self.make_bot(player=0)
        bot.decide(obs_for("battlecats"))
        bot.on_action_result(self.result())
        rec = bot.decisions[-1]
        self.assertIs(rec.engine_valid, False)
        self.assertEqual(rec.engine_reason, "insufficient_money")
        bot.decide(obs_for("battlecats"))
        text = self.last_user()
        self.assertIn('前回のあなたの行動: {"action":"spawn","unit":"shield"}', text)
        self.assertIn("無効", text)
        self.assertIn("insufficient_money", text)
        self.assertIsNone(bot.decisions[-1].engine_valid)

    def test_valid_result(self):
        bot = self.make_bot(player=0)
        bot.decide(obs_for("battlecats"))
        bot.on_action_result(self.result(valid=True, reason="ok"))   # エンジンは有効でも reason="ok" を返す
        self.assertIs(bot.decisions[-1].engine_valid, True)
        self.assertIsNone(bot.decisions[-1].engine_reason)
        bot.decide(obs_for("battlecats"))
        self.assertIn("→ 有効", self.last_user())

    def test_other_seat_result_is_ignored(self):
        bot = self.make_bot(player=0)
        bot.decide(obs_for("battlecats"))
        bot.on_action_result(self.result(player=1))
        self.assertIsNone(bot.decisions[-1].engine_valid)
        bot.decide(obs_for("battlecats"))
        self.assertIn("結果は未通知", self.last_user())

    def test_result_before_any_decision_is_ignored(self):
        bot = self.make_bot(player=0)
        bot.on_action_result(self.result())
        self.assertEqual(bot.decisions, [])
        bot.decide(obs_for("battlecats"))
        self.assertIn("前回のあなたの行動: なし", self.last_user())

    def test_works_without_hooks(self):
        bot = self.make_bot()
        for t in (1, 2, 3):
            self.assertEqual(bot.decide(obs_for("battlecats", tick=t)), {"action": "spawn", "unit": "shield"})
        self.assertEqual(len(bot.decisions), 3)
        self.assertIn("結果は未通知", self.last_user())
        self.assertIn("直近の出来事: なし", self.last_user())


class RaiseModeTests(HookTestCase):
    def test_raise_records_then_raises_japanese_error(self):
        self.server.push(reply("壊れた応答"))
        bot = self.make_bot(on_failure="raise")
        with self.assertRaises(LlmDecisionError) as cm:
            bot.decide(obs_for("battlecats", tick=4))
        e = cm.exception
        self.assertIn("ローカルLLMの応答が行動の形ではありません", str(e))
        self.assertEqual(len(bot.decisions), 1)
        rec = bot.decisions[0]
        self.assertIs(e.record, rec)
        self.assertEqual(rec.outcome, "malformed")
        self.assertEqual(rec.detail, str(e))
        self.assertEqual(rec.action, WAIT)
        self.assertTrue(rec.waited)

    def test_raise_on_timeout_and_unavailable(self):
        self.server.push(reply(OK, delay=1.5))
        bot = self.make_bot(on_failure="raise", timeout_s=0.3)
        with self.assertRaises(LlmDecisionError) as cm:
            bot.decide(obs_for("battlecats"))
        self.assertIn("0.3秒以内に届きませんでした", str(cm.exception))
        self.assertEqual(bot.decisions[0].outcome, "timeout")
        st = LlmSettings(model="qwen3:4b", timeout_s=10.0, base_url=f"http://127.0.0.1:{free_port()}")
        bot2 = LlmBot("battlecats", catalog_for("battlecats"), st, on_failure="raise")
        with self.assertRaises(LlmDecisionError) as cm2:
            bot2.decide(obs_for("battlecats"))
        self.assertIn("ollama serve", str(cm2.exception))
        self.assertEqual(bot2.decisions[0].outcome, "unavailable")

    def test_raise_mode_success_returns_action(self):
        bot = self.make_bot(on_failure="raise")
        self.assertEqual(bot.decide(obs_for("battlecats")), {"action": "spawn", "unit": "shield"})


class FactoryTests(HookTestCase):
    def test_factory_returns_new_bot_per_match(self):
        st = LlmSettings(model="qwen3:4b", base_url=self.server.base_url)
        make = LlmBot.factory("battlecats", catalog_for("battlecats"), st)
        a = make(1, 0)
        b = make(1, 1)
        c = make(2, 0)
        self.assertIsInstance(a, LlmBot)
        self.assertIsNot(a, c)
        self.assertEqual((a.player, b.player), (0, 1))
        self.assertEqual(a.on_failure, "wait")
        a.decide(obs_for("battlecats", player=0))
        self.assertEqual(len(a.decisions), 1)
        self.assertEqual(c.decisions, [])

    def test_factory_shares_given_client(self):
        from llm_agent.ollama_client import OllamaClient
        client = OllamaClient(self.server.base_url)
        st = LlmSettings(model="qwen3:4b")
        make = LlmBot.factory("clash", catalog_for("clash"), st, client=client)
        bot = make(0, 1)
        self.assertIs(bot.client, client)
        self.assertEqual(bot.game, "clash")


if __name__ == "__main__":
    unittest.main()
