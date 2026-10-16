"""モックとの窓口の一致のテスト(要件 1.1, 1.4、設計 Testing Strategy の test_parity.py)。

同じボット(待機と agent-loop-mock のクラクラ型の方針)とフックでモックと本物を回し、公開名・シナリオの項目・
行動結果のキー・フックの呼び順・判断点の tick 列が一致することを確かめる。基準はモックの振る舞い。
ルールの値は両者で違うため、比較には同じ項目値のシナリオを両方に作って使う(最大tick は両方とも
タウンホールが壊れない長さにする)。
"""
import dataclasses
import inspect
import unittest

import helpers  # noqa: F401  sys.path の設定
from helpers import WAIT

from agent_mock import AgentMock, ClashScriptPolicy, FixedPolicy  # noqa: E402
import clash_engine as real  # noqa: E402
import clash_mock as mock  # noqa: E402

ENGINES = (("mock", mock), ("real", real))


def scenario(mod, **kw):
    """両エンジンで同じ項目値のシナリオ(モックの項目だけを指定する)。"""
    base = dict(name="parity", seed=7, width=20, height=12, max_ticks=60, interval=5, state_interval=10,
                start_money=300)
    base.update(kw)
    return mod.Scenario(**base)


def policies():
    yield "wait", lambda: FixedPolicy(dict(WAIT))
    yield "script", ClashScriptPolicy


def public(obj):
    return {n for n in dir(obj) if not n.startswith("_")}


class TraceBot:
    """フックの呼び出しを (種類, 陣営, tick) の列で記録するボット。stop_at 回目の判断で打ち切りを求める。"""

    def __init__(self, player, policy, log, stop_at=None):
        self.player, self.policy, self.log, self.stop_at = player, policy, log, stop_at
        self.tick = None
        self.decisions = 0

    def on_events(self, events):
        self.log.append(("events", self.player, self.tick))

    def decide(self, obs):
        self.tick = obs["tick"]
        self.decisions += 1
        self.log.append(("decide", self.player, obs["tick"]))
        return self.policy(obs)

    def stop_requested(self):
        self.log.append(("stop_requested", self.player, self.tick))
        return self.stop_at is not None and self.decisions >= self.stop_at

    def on_action_result(self, result):
        self.log.append(("result", self.player, result["tick"], tuple(sorted(result))))


class PublicApiParityTests(unittest.TestCase):
    def test_public_names(self):
        expected = set(mock.__all__) - {"ClashArena"}   # 内部の盤面クラスの名前だけは本物では Arena
        self.assertLessEqual(expected, set(real.__all__))
        for name in expected:
            self.assertTrue(hasattr(real, name), name)
        self.assertIn("Arena", real.__all__)

    def test_scenario_fields_include_mock_fields(self):
        mock_fields = [f.name for f in dataclasses.fields(mock.Scenario)]
        real_fields = [f.name for f in dataclasses.fields(real.Scenario)]
        self.assertEqual(real_fields[:len(mock_fields)], mock_fields)
        self.assertEqual(set(real.SCENARIOS), set(mock.SCENARIOS))
        for name, sc in real.SCENARIOS.items():
            m = mock.SCENARIOS[name]
            self.assertEqual(sc.name, name)
            self.assertEqual((sc.seed, sc.width, sc.height, sc.interval, sc.state_interval),
                             (m.seed, m.width, m.height, m.interval, m.state_interval), name)

    def test_match_and_result_shapes(self):
        self.assertEqual(public(real.Match), public(mock.Match))
        for name in public(mock.Match):
            m_attr, r_attr = getattr(mock.Match, name), getattr(real.Match, name)
            self.assertEqual(type(m_attr), type(r_attr), name)
            if inspect.isfunction(m_attr):
                self.assertEqual(list(inspect.signature(r_attr).parameters),
                                 list(inspect.signature(m_attr).parameters), name)
        self.assertEqual([f.name for f in dataclasses.fields(real.MatchResult)],
                         [f.name for f in dataclasses.fields(mock.MatchResult)])
        self.assertEqual(public(real.MatchResult), public(mock.MatchResult))
        self.assertEqual(list(inspect.signature(real.run_match).parameters),
                         list(inspect.signature(mock.run_match).parameters))
        self.assertEqual(list(inspect.signature(real.Match.__init__).parameters),
                         list(inspect.signature(mock.Match.__init__).parameters))
        self.assertEqual(list(inspect.signature(real.catalog).parameters),
                         list(inspect.signature(mock.catalog).parameters))

    def test_replay_header_shape(self):
        heads = []
        for _, mod in ENGINES:
            r = mod.run_match([AgentMock(FixedPolicy(WAIT))] * 2, scenario(mod, max_ticks=10))
            heads.append(sorted(r.replay()[0]))
        self.assertEqual(heads[0], heads[1])


class BehaviourParityTests(unittest.TestCase):
    def test_action_result_keys_and_misuse(self):
        for action in (WAIT, {"action": "build", "building": "tower", "x": 3, "y": 3},
                       {"action": "build", "building": "tower", "x": 15, "y": 3},
                       {"action": "upgrade", "building_id": 99}, {"action": "deploy", "unit": "soldier", "x": 3, "y": 3},
                       {"action": "bogus"}, {"action": "train", "unit": "dragon"}, "garbage"):
            shapes = []
            for _, mod in ENGINES:
                m = mod.Match(scenario(mod))
                m.open_decision(0)
                res = m.apply(0, action)
                shapes.append((sorted(res), res["valid"], res["reason"], res["action_seq"], res["tick"],
                               res["action"], res["money_before"], [e["event"] for e in res["events"]]))
                with self.assertRaises(RuntimeError):
                    m.apply(0, WAIT)
                m.apply(1, WAIT)
                m.advance()
                with self.assertRaises(RuntimeError):
                    m.apply(1, WAIT)
            self.assertEqual(shapes[0], shapes[1], action)

    def test_hook_call_order(self):
        for label, make in policies():
            for stop_at in (None, 3):
                traces = []
                for _, mod in ENGINES:
                    log = []
                    bots = [TraceBot(0, make(), log), TraceBot(1, make(), log, stop_at=stop_at)]
                    r = mod.run_match(bots, scenario(mod, max_ticks=40))   # モックのタウンホールが残る長さ
                    traces.append((log, r.stopped_by, r.summary["ticks"], len(r.actions),
                                   r.events[-1]["event"], r.events[-1].get("stopped_by")))
                self.assertEqual(traces[0], traces[1], (label, stop_at))

    def test_decision_point_ticks(self):
        for interval in (3, 5):
            ticks = []
            for _, mod in ENGINES:
                m = mod.Match(scenario(mod, interval=interval, max_ticks=40))
                seen = []
                while not m.finished():
                    if m.at_decision_point():
                        seen.append(m.tick)
                        m.apply(0, WAIT)
                        m.apply(1, WAIT)
                    m.advance()
                r = m.finish()
                ticks.append((seen, [s["tick"] for s in r.states], r.summary["ticks"]))
            self.assertEqual(ticks[0], ticks[1], interval)

    def test_named_scenarios_decision_ticks_with_script_bots(self):
        """名前つきのシナリオは最大tickが違うので、判断点が間隔の倍数だけであることを両方で確かめる。"""
        for _, mod in ENGINES:
            for name, sc in mod.SCENARIOS.items():
                for _, make in policies():
                    r = mod.run_match([AgentMock(make()), AgentMock(make())], name)
                    ticks = sorted({a["tick"] for a in r.actions})
                    self.assertEqual(ticks, list(range(0, r.summary["ticks"], sc.interval)), (mod.__name__, name))

    def test_summary_shares_required_keys(self):
        keys = []
        for _, mod in ENGINES:
            r = mod.run_match([AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())],
                              scenario(mod, max_ticks=40))
            keys.append(set(r.summary))
        self.assertLessEqual(keys[0], keys[1])


if __name__ == "__main__":
    unittest.main()
