import unittest

import helpers  # noqa: F401  (sys.path の設定)
import live_arena  # noqa: F401
from live_arena.config import (
    DEFAULT_SPEED, MODES, OPERATORS, SPEEDS, AgentSpec, ApprovalPolicy, ConfigError, MatchConfig,
    SideConfig, parse_match_config, tick_seconds)


def doc(**kw):
    base = {"game": "battlecats", "scenario": "basic", "seed": 1}
    base.update(kw)
    return base


class SpeedTests(unittest.TestCase):
    def test_speed_table(self):
        self.assertEqual(list(SPEEDS), ["0.5x", "1x", "2x", "4x", "max"])
        self.assertEqual(SPEEDS["1x"], 5.0)
        self.assertEqual(SPEEDS["0.5x"], 2.5)
        self.assertEqual(SPEEDS["2x"], 10.0)
        self.assertEqual(SPEEDS["4x"], 20.0)
        self.assertIsNone(SPEEDS["max"])
        self.assertEqual(DEFAULT_SPEED, "1x")

    def test_tick_seconds(self):
        self.assertAlmostEqual(tick_seconds("1x"), 0.2)
        self.assertAlmostEqual(tick_seconds("0.5x"), 0.4)
        self.assertAlmostEqual(tick_seconds("4x"), 0.05)
        self.assertIsNone(tick_seconds("max"))
        with self.assertRaises(ConfigError) as cm:
            tick_seconds("3x")
        self.assertIn("選べる値", str(cm.exception))


class ParseTests(unittest.TestCase):
    def test_defaults(self):
        cfg = parse_match_config({"game": "battlecats"})
        self.assertIsInstance(cfg, MatchConfig)
        self.assertEqual(cfg.scenario, "basic")
        self.assertIsNone(cfg.seed)
        self.assertIsNone(cfg.max_ticks)
        self.assertEqual(cfg.mode, "sync")
        self.assertEqual(cfg.speed, "1x")
        self.assertEqual(cfg.approval, ApprovalPolicy())
        self.assertEqual(cfg.approval.on_timeout, "wait")
        self.assertIsNone(cfg.approval.timeout_s)
        self.assertTrue(cfg.approval.pause_on_proposal)
        self.assertEqual(len(cfg.sides), 2)
        for s in cfg.sides:
            self.assertEqual(s, SideConfig(agent=AgentSpec(kind="policy", name="threshold"), operator="agent"))

    def test_clash_default_policy(self):
        cfg = parse_match_config({"game": "clash"})
        self.assertEqual(cfg.sides[0].agent.name, "script")

    def test_full_document(self):
        cfg = parse_match_config(doc(
            max_ticks=50, mode="realtime", speed="max",
            sides=[{"agent": {"kind": "policy", "name": "random"}, "operator": "agent_approval"},
                   {"agent": {"kind": "http", "url": "http://127.0.0.1:8765/decide", "timeout_s": 3},
                    "operator": "human"}],
            approval={"pause_on_proposal": False, "timeout_s": 5, "on_timeout": "execute"}))
        self.assertEqual(cfg.max_ticks, 50)
        self.assertEqual(cfg.mode, "realtime")
        self.assertEqual(cfg.speed, "max")
        self.assertEqual(cfg.sides[0], SideConfig(AgentSpec("policy", name="random"), "agent_approval"))
        self.assertEqual(cfg.sides[1].agent, AgentSpec("http", url="http://127.0.0.1:8765/decide", timeout_s=3.0))
        self.assertEqual(cfg.sides[1].operator, "human")
        self.assertEqual(cfg.approval, ApprovalPolicy(False, 5.0, "execute"))
        self.assertIsInstance(cfg.sides, tuple)

    def test_localhost_url_ok(self):
        cfg = parse_match_config(doc(sides=[{"agent": {"kind": "http", "url": "http://localhost:9000/decide"}}, {}]))
        self.assertEqual(cfg.sides[0].agent.url, "http://localhost:9000/decide")
        self.assertEqual(cfg.sides[1].agent.name, "threshold")

    def test_to_dict_round_trip(self):
        cfg = parse_match_config(doc(sides=[{"operator": "human"}, {"agent": {"kind": "policy", "name": "wait"}}]))
        self.assertEqual(parse_match_config(cfg.to_dict()), cfg)

    def test_choices(self):
        self.assertEqual(OPERATORS, ("agent", "human", "agent_approval"))
        self.assertEqual(MODES, ("sync", "realtime"))


class ErrorTests(unittest.TestCase):
    def assertConfigError(self, d, *words):
        with self.assertRaises(ConfigError) as cm:
            parse_match_config(d)
        msg = str(cm.exception)
        for w in words:
            self.assertIn(w, msg)
        return msg

    def test_not_a_dict(self):
        self.assertConfigError([], "設定")

    def test_unknown_game(self):
        self.assertConfigError({"game": "chess"}, "ゲーム「chess」", "選べる値", "battlecats", "clash")

    def test_missing_game(self):
        self.assertConfigError({}, "ゲーム", "選べる値", "battlecats")

    def test_unknown_scenario(self):
        self.assertConfigError(doc(scenario="nope"), "シナリオ「nope」", "選べる値", "basic")

    def test_unknown_policy(self):
        self.assertConfigError(doc(sides=[{"agent": {"kind": "policy", "name": "zzz"}}, {}]),
                               "方針「zzz」", "選べる値", "threshold")

    def test_policy_of_other_game(self):
        self.assertConfigError({"game": "clash", "sides": [{"agent": {"kind": "policy", "name": "threshold"}}, {}]},
                               "方針「threshold」", "script")

    def test_unknown_operator(self):
        self.assertConfigError(doc(sides=[{"operator": "robot"}, {}]),
                               "操作者「robot」", "選べる値", "agent", "human", "agent_approval")

    def test_unknown_mode(self):
        self.assertConfigError(doc(mode="turbo"), "判断モード「turbo」", "sync", "realtime")

    def test_unknown_speed(self):
        self.assertConfigError(doc(speed="10x"), "速さ「10x」", "0.5x", "max")

    def test_unknown_agent_kind(self):
        self.assertConfigError(doc(sides=[{"agent": {"kind": "llm"}}, {}]), "エージェントの種類「llm」", "policy", "http")

    def test_remote_url_rejected(self):
        for url in ("http://192.168.0.5:8000/decide", "http://example.com/decide", "http://10.0.0.1/decide"):
            msg = self.assertConfigError(doc(sides=[{"agent": {"kind": "http", "url": url}}, {}]), "自分のPC")
            self.assertIn(url, msg)

    def test_bad_url_scheme(self):
        self.assertConfigError(doc(sides=[{"agent": {"kind": "http", "url": "ftp://127.0.0.1/x"}}, {}]), "URL")

    def test_missing_url(self):
        self.assertConfigError(doc(sides=[{"agent": {"kind": "http"}}, {}]), "URL")

    def test_sides_length(self):
        self.assertConfigError(doc(sides=[{}]), "陣営", "2")

    def test_seed_and_max_ticks(self):
        self.assertConfigError(doc(seed="a"), "乱数シード")
        self.assertConfigError(doc(seed=True), "乱数シード")
        self.assertConfigError(doc(max_ticks=0), "最大tick")
        self.assertConfigError(doc(max_ticks=1.5), "最大tick")

    def test_approval(self):
        self.assertConfigError(doc(approval={"timeout_s": -1}), "承認の期限")
        self.assertConfigError(doc(approval={"timeout_s": "x"}), "承認の期限")
        self.assertConfigError(doc(approval={"on_timeout": "skip"}), "期限切れ", "execute", "wait")
        self.assertConfigError(doc(approval={"pause_on_proposal": "yes"}), "一時停止")
        self.assertConfigError(doc(approval=[]), "承認")

    def test_agent_timeout(self):
        self.assertConfigError(
            doc(sides=[{"agent": {"kind": "http", "url": "http://127.0.0.1:1/d", "timeout_s": 0}}, {}]), "応答の期限")

    def test_config_error_is_value_error(self):
        self.assertTrue(issubclass(ConfigError, ValueError))


if __name__ == "__main__":
    unittest.main()
