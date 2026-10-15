"""3.5 コンテナ内ボットの判断の仲介(SandboxedBot、3.1〜3.5)。偽のコンテナ部品と偽の時計で確かめる。"""
import json
import unittest

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.sandbox.protocol import ContainerSpec
from arena_runner.sandbox.sandboxed_bot import SandboxDecisionError, SandboxedBot
from arena_runner.settings import RunLimits, SandboxSettings

from fakes import EOF, OVERSIZE, FakeClock, FakeContainerSession, reply

LIMITS = RunLimits(decision_timeout_s=1.0, match_think_budget_s=3.0, startup_timeout_s=5.0)
SOURCE = "def decide(obs):\n    return {'action': 'wait'}\n"


def _action(seq, action=None, delay=0.0):
    return reply({"type": "action", "seq": seq, "action": action or {"action": "wait"}}, delay=delay)


def make(on_decide=None, on_load=None, limits=LIMITS, start=True):
    """on_decide(seq, obs) / on_load() が返す応答の一覧で振る舞いを決めた SandboxedBot。"""
    clock = FakeClock()

    def responder(msg):
        if msg.get("type") == "load":
            return on_load() if on_load else [reply({"type": "ready"})]
        if msg.get("type") == "decide":
            return on_decide(msg["seq"], msg["obs"]) if on_decide else [_action(msg["seq"])]
        return []

    sess = FakeContainerSession(ContainerSpec.new("t", SandboxSettings()), responder, clock, stderr="trace")
    bot = SandboxedBot(sess, SOURCE, limits, clock=clock)
    if start:
        bot.start()
    return bot, sess, clock


def sent_types(sess):
    return [json.loads(s)["type"] for s in sess.sent]


class StartupTests(unittest.TestCase):
    def test_ready(self):
        bot, sess, _ = make()
        self.assertTrue(bot.ready)
        self.assertEqual(json.loads(sess.sent[0]), {"type": "load", "source": SOURCE})

    def test_startup_timeout(self):
        bot, sess, clock = make(on_load=lambda: [reply({"type": "ready"}, delay=6.0)])
        self.assertFalse(bot.ready)
        self.assertTrue(bot.halted)
        self.assertEqual(bot.halt_reason, "startup_failed")
        self.assertAlmostEqual(clock(), 5.0)
        self.assertGreaterEqual(sess.close_count, 1)        # コンテナを止める
        for _ in range(3):
            with self.assertRaises(SandboxDecisionError) as cm:
                bot.decide({"tick": 1})
            self.assertEqual(cm.exception.kind, "startup_failed")
        self.assertEqual(sent_types(sess), ["load"])        # 判断は送らない

    def test_load_error_and_exit_are_startup_failures(self):
        for replies in ([reply({"type": "load_error", "error": "SyntaxError: x"})], [EOF], [OVERSIZE]):
            bot, sess, _ = make(on_load=lambda r=replies: r)
            self.assertEqual(bot.halt_reason, "startup_failed", replies)
            self.assertTrue(sess.closed)

    def test_garbage_before_ready_is_skipped(self):
        bot, _, _ = make(on_load=lambda: [reply("noise"), reply({"type": "ready"})])
        self.assertTrue(bot.ready)

    def test_decide_starts_lazily(self):
        bot, sess, _ = make(start=False)
        self.assertEqual(bot.decide({"tick": 1}), {"action": "wait"})
        self.assertEqual(sent_types(sess), ["load", "decide"])


class DecideTests(unittest.TestCase):
    def test_normal_decision_passes_obs_and_action(self):
        bot, sess, clock = make(on_decide=lambda seq, obs: [_action(seq, {"action": "spawn", "t": obs["tick"]},
                                                                    delay=0.25)])
        self.assertEqual(bot.decide({"tick": 4}), {"action": "spawn", "t": 4})
        self.assertEqual(json.loads(sess.sent[1]), {"type": "decide", "seq": 1, "obs": {"tick": 4}})
        self.assertEqual(bot.decide({"tick": 5}), {"action": "spawn", "t": 5})
        self.assertEqual(json.loads(sess.sent[2])["seq"], 2)
        self.assertAlmostEqual(bot.think_seconds, 0.5)

    def _kind(self, bot, obs=None):
        with self.assertRaises(SandboxDecisionError) as cm:
            bot.decide(obs or {"tick": 1})
        return cm.exception

    def test_timeout_is_anomaly_and_continues(self):
        bot, _, _ = make(on_decide=lambda seq, obs: [] if seq == 1 else [_action(seq)])
        self.assertEqual(self._kind(bot).kind, "timeout")
        self.assertFalse(bot.halted)
        self.assertEqual(bot.decide({"tick": 2}), {"action": "wait"})

    def test_late_old_seq_reply_is_discarded(self):
        def on_decide(seq, obs):
            if seq == 1:
                return [_action(1, {"action": "late"}, delay=1.5)]
            return [_action(seq, {"action": "fresh"})]

        bot, _, _ = make(on_decide=on_decide)
        self.assertEqual(self._kind(bot).kind, "timeout")
        self.assertEqual(bot.decide({"tick": 2}), {"action": "fresh"})   # 遅れて届いた seq=1 は捨てる

    def test_flood_of_unrequested_replies_halts(self):
        flood = [_action(0) for _ in range(40)]          # 要求していない(古い連番の)応答を大量に返す
        bot, sess, _ = make(on_decide=lambda seq, obs: flood + [_action(seq)])
        with self.assertRaises(SandboxDecisionError) as cm:
            bot.decide({"tick": 1})
        self.assertEqual(cm.exception.kind, "garbage")
        self.assertTrue(bot.halted)
        self.assertEqual(bot.halt_reason, "flood")
        self.assertGreaterEqual(sess.close_count, 1)
        with self.assertRaises(SandboxDecisionError) as cm:
            bot.decide({"tick": 2})
        self.assertEqual(cm.exception.kind, "halted")

    def test_few_stale_replies_are_tolerated(self):
        bot, _, _ = make(on_decide=lambda seq, obs: [_action(0) for _ in range(3)] + [_action(seq)])
        self.assertEqual(bot.decide({"tick": 1}), {"action": "wait"})
        self.assertFalse(bot.halted)

    def test_flood_before_ready_is_startup_failure(self):
        bot, _, _ = make(on_load=lambda: [reply("noise") for _ in range(40)] + [reply({"type": "ready"})])
        self.assertFalse(bot.ready)
        self.assertEqual(bot.halt_reason, "startup_failed")

    def test_garbage_reply(self):
        for bad in ("not json", "[1, 2]", json.dumps({"type": "hello", "seq": 1}),
                    json.dumps({"type": "action", "seq": 1})):
            bot, _, _ = make(on_decide=lambda seq, obs, b=bad: [reply(b)])
            err = self._kind(bot)
            self.assertEqual(err.kind, "garbage", bad)
            self.assertFalse(bot.halted)

    def test_bot_exception(self):
        bot, _, _ = make(on_decide=lambda seq, obs: [reply({"type": "error", "seq": seq, "error": "ValueError: bad"})])
        err = self._kind(bot)
        self.assertEqual(err.kind, "error")
        self.assertIn("ValueError: bad", str(err))
        self.assertFalse(bot.halted)

    def test_oversize_halts(self):
        bot, sess, _ = make(on_decide=lambda seq, obs: [reply("x" * 70000)])
        self.assertEqual(self._kind(bot).kind, "oversize")
        self.assertTrue(bot.halted)
        self.assertTrue(sess.closed)
        self.assertEqual(self._kind(bot).kind, "halted")

    def test_container_exit_halts_and_stops_sending(self):
        bot, sess, _ = make(on_decide=lambda seq, obs: [EOF])
        self.assertEqual(self._kind(bot).kind, "halted")
        self.assertTrue(bot.halted)
        self.assertTrue(sess.closed)
        n = len(sess.sent)
        for _ in range(3):
            self.assertEqual(self._kind(bot).kind, "halted")
        self.assertEqual(len(sess.sent), n)

    def test_think_budget_exceeded_halts(self):
        # 判断ごとに 0.9 秒(制限時間内)。合計 3.0 秒の予算: 3回で 2.7 秒、4回目は残り 0.3 秒で時間切れ → 停止
        bot, sess, clock = make(on_decide=lambda seq, obs: [_action(seq, delay=0.9)])
        for _ in range(3):
            bot.decide({"tick": 1})
        self.assertEqual(self._kind(bot).kind, "timeout")
        self.assertTrue(bot.halted)
        self.assertEqual(bot.halt_reason, "budget_exceeded")
        self.assertAlmostEqual(bot.think_seconds, 3.0)
        self.assertTrue(sess.closed)
        n = len(sess.sent)
        self.assertEqual(self._kind(bot).kind, "halted")
        self.assertEqual(len(sess.sent), n)

    def test_decision_error_is_plain_exception(self):
        # エンジンの run_match は Exception を捕まえて待機にする
        self.assertTrue(issubclass(SandboxDecisionError, Exception))


class CloseTests(unittest.TestCase):
    def test_close_stops_and_removes(self):
        bot, sess, _ = make()
        bot.decide({"tick": 1})
        bot.close()
        bot.close()
        self.assertTrue(sess.closed)
        self.assertGreaterEqual(sess.close_count, 1)
        with self.assertRaises(SandboxDecisionError) as cm:
            bot.decide({"tick": 2})
        self.assertEqual(cm.exception.kind, "halted")


if __name__ == "__main__":
    unittest.main()
