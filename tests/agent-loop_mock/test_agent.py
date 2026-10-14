import json
import pathlib
import sys
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from arena_interface.http_client import AgentHttpError, HttpBot  # noqa: E402
from agent_mock import (AgentMock, Faults, FixedPolicy, RandomPolicy, RuleBotPolicy, ThresholdPolicy, serve)  # noqa: E402
from battlecats_mock import run_match  # noqa: E402

OBS = {"game": "battlecats", "tick": 0, "player": 0, "money": 150, "income": 10, "my_base_hp": 1000,
       "enemy_base_hp": 1000, "my_units": [], "enemy_units": [], "available_actions": ["spawn", "upgrade_income", "wait"]}


class PolicyTests(unittest.TestCase):
    def test_threshold_policy_returns_valid_actions(self):
        p = ThresholdPolicy()
        for money in (0, 49, 50, 100, 150, 250):
            self.assertEqual(v.validate_action(p(dict(OBS, money=money))), [])

    def test_random_policy_is_valid_and_reproducible(self):
        a = [RandomPolicy("battlecats", 5)(OBS) for _ in range(3)]
        b = [RandomPolicy("battlecats", 5)(OBS) for _ in range(3)]
        self.assertEqual(a[0], b[0])
        for x in (RandomPolicy("battlecats", 1)(OBS) for _ in range(50)):
            self.assertEqual(v.validate_action(x), [])

    def test_rule_bot_policy_runs_sample(self):
        doc = json.loads((ROOT / "arena-interface" / "samples" / "rule_bot_battlecats.json").read_text(encoding="utf-8"))
        pol = RuleBotPolicy(doc)
        self.assertEqual(pol(dict(OBS, money=0))["action"], "wait")
        self.assertEqual(pol(dict(OBS, money=120))["action"], "spawn")
        r = run_match([AgentMock(pol), AgentMock(ThresholdPolicy())], "basic")
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_rule_bot_policy_rejects_invalid_doc(self):
        with self.assertRaises(ValueError):
            RuleBotPolicy({"schema_version": "0.1", "game": "battlecats",
                           "rules": [{"when": "always", "do": {"action": "teleport"}}]})


class FaultTests(unittest.TestCase):
    def test_faults(self):
        a = AgentMock(FixedPolicy({"action": "wait"}), Faults(timeout_ticks={1}, error_ticks={2}, invalid_ticks={3},
                                                               garbage_ticks={4}))
        with self.assertRaises(TimeoutError):
            a.decide(dict(OBS, tick=1))
        with self.assertRaises(RuntimeError):
            a.decide(dict(OBS, tick=2))
        self.assertTrue(v.validate_action(a.decide(dict(OBS, tick=3))))
        self.assertTrue(v.validate_action(a.decide(dict(OBS, tick=4))))
        self.assertEqual(a.decide(dict(OBS, tick=5)), {"action": "wait"})
        self.assertEqual(a.calls, 5)


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()

    def start(self, agent):
        s, url = serve(agent)
        self.servers.append(s)
        return url

    def test_decide_roundtrip_and_match(self):
        url = self.start(AgentMock(ThresholdPolicy()))
        self.assertEqual(HttpBot(url).decide(OBS)["action"], "spawn")
        r = run_match([HttpBot(url), AgentMock(ThresholdPolicy())], "short")
        self.assertEqual(v.validate_replay(r.replay()), [])
        self.assertFalse(any(e["event"] == "bot_error" for e in r.events))

    def test_rejects_non_conforming_observation(self):
        url = self.start(AgentMock(ThresholdPolicy()))
        with self.assertRaises(AgentHttpError) as cm:
            HttpBot(url).decide({"tick": "x"})
        self.assertEqual(cm.exception.code, 400)

    def test_agent_errors_become_bot_errors_in_match(self):
        url = self.start(AgentMock(ThresholdPolicy(), Faults(error_ticks={0}, timeout_ticks={5})))
        r = run_match([HttpBot(url), AgentMock(ThresholdPolicy())], "short")
        self.assertEqual(sum(e["event"] == "bot_error" for e in r.events), 2)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_latency_exceeding_timeout(self):
        url = self.start(AgentMock(ThresholdPolicy(), Faults(latency_s=0.5)))
        t = time.time()
        with self.assertRaises(Exception):
            HttpBot(url, timeout=0.1).decide(OBS)
        self.assertLess(time.time() - t, 0.45)

    def test_loopback_only(self):
        with self.assertRaises(ValueError):
            HttpBot("http://example.com/decide")
        with self.assertRaises(ValueError):
            serve(AgentMock(ThresholdPolicy()), host="0.0.0.0")


if __name__ == "__main__":
    unittest.main()
