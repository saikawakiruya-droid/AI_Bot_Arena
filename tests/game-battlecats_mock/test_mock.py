import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import SCHEMA_VERSION  # noqa: E402
from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, Faults, ThresholdPolicy, FixedPolicy, RandomPolicy  # noqa: E402
from battlecats_mock import run_match, SCENARIOS, Scenario, catalog  # noqa: E402


def bots():
    return [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())]


class MockEngineTests(unittest.TestCase):
    def test_outputs_conform_to_contract(self):
        for name in SCENARIOS:
            r = run_match(bots(), name)
            self.assertEqual(v.validate_replay(r.replay()), [], name)
            for e in r.events:
                self.assertEqual(v.validate_event(e), [], e)

    def test_observations_conform(self):
        seen = []

        class Spy:
            def decide(self, obs):
                seen.append(obs)
                return {"action": "wait"}
        run_match([Spy(), Spy()], "short")
        self.assertTrue(seen)
        for o in seen:
            self.assertEqual(v.validate_observation(o), [], o)

    def test_deterministic_and_seed_matters(self):
        a = run_match(bots(), "basic").events
        b = run_match(bots(), "basic").events
        self.assertEqual(a, b)
        other = run_match(bots(), Scenario("basic", seed=99, max_ticks=400)).states
        base = run_match(bots(), "basic").states
        self.assertNotEqual(other, base)  # v0.1 では seed が結果に影響しなかった

    def test_decisive_scenario_has_winner(self):
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"})),
                       AgentMock(FixedPolicy({"action": "wait"}))], "decisive")
        self.assertEqual(r.summary["winner"], 0)
        self.assertEqual(r.summary["base_hp"][1], 0)
        self.assertLess(r.summary["ticks"], 400)

    def test_invalid_actions_logged_not_fatal(self):
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}), Faults(invalid_ticks={0, 5}, garbage_ticks={10})),
                       AgentMock(FixedPolicy({"action": "wait"}))], "short")
        reasons = [e["reason"] for e in r.events if e["event"] == "invalid_action"]
        self.assertEqual(reasons.count("unknown_action"), 3)
        self.assertGreater(r.summary["invalid_action_rate"], 0)

    def test_insufficient_money_and_bot_errors(self):
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}), Faults(timeout_ticks={0, 5}, error_ticks={10})),
                       AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}))], "short")
        errs = [e for e in r.events if e["event"] == "bot_error"]
        self.assertEqual(len(errs), 3)
        self.assertTrue(any(e["event"] == "invalid_action" and e["reason"] == "insufficient_money" for e in r.events))

    def test_unit_limit(self):
        # 基地HPを十分大きくし、上限到達より前に試合が終わらないようにする
        sc = Scenario("rich", seed=1, max_ticks=300, start_money=3000, base_hp=1_000_000)
        r = run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"})),
                       AgentMock(FixedPolicy({"action": "wait"}))], sc)
        self.assertTrue(any(e["reason"] == "unit_limit" for e in r.events if e["event"] == "invalid_action"))
        self.assertEqual(sum(1 for e in r.events if e["event"] == "spawn" and e["player"] == 0), 30)
        mine = [a for a in r.actions if a["player"] == 0]
        self.assertTrue(all(a["valid"] for a in mine[:30]))
        self.assertTrue(mine[30:])
        self.assertTrue(all(not a["valid"] and a["reason"] == "unit_limit" for a in mine[30:]))


# 修正前のエンジンで ThresholdPolicy 同士を戦わせたときの集計(資金上限の修正で変わらないこと)
EXPECTED_SUMMARIES = {
    "basic": {"schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 185, "seed": 1,
              "base_hp": [0, 0], "money": [20, 20], "action_count": 74, "invalid_actions": 0,
              "invalid_action_rate": 0.0, "damage_dealt": [1000, 1000]},
    "short": {"schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 20, "seed": 2,
              "base_hp": [1000, 1000], "money": [40, 40], "action_count": 8, "invalid_actions": 0,
              "invalid_action_rate": 0.0, "damage_dealt": [0, 0]},
    "decisive": {"schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 90, "seed": 3,
                 "base_hp": [0, 0], "money": [30, 30], "action_count": 36, "invalid_actions": 0,
                 "invalid_action_rate": 0.0, "damage_dealt": [120, 120]},
}


class MoneyCapTests(unittest.TestCase):
    def test_existing_scenarios_summary_unchanged(self):
        self.assertEqual(set(EXPECTED_SUMMARIES), set(SCENARIOS))
        for name, expected in EXPECTED_SUMMARIES.items():
            self.assertEqual(baseline_summary(run_match(bots(), name).summary), expected, name)

    def test_income_never_reduces_money_above_cap(self):
        seen = []

        class Spy:
            def decide(self, obs):
                seen.append((obs["tick"], obs["money"]))
                return {"action": "wait"}
        sc = Scenario("rich", seed=1, max_ticks=30, start_money=3000)
        r = run_match([Spy(), Spy()], sc)
        self.assertTrue(seen)
        for tick, money in seen:
            self.assertGreaterEqual(money, 3000, tick)
        self.assertEqual(r.summary["money"], [3000, 3000])


class Once:
    """最初の判断だけ指定の行動、以降は待機するボット。"""
    def __init__(self, action):
        self.action = action

    def decide(self, obs):
        a, self.action = self.action, {"action": "wait"}
        return a


def first_result(action, money):
    sc = Scenario("probe", seed=1, max_ticks=1, start_money=money)
    r = run_match([Once(action), Once({"action": "wait"})], sc)
    return r.actions[0]


class CatalogTests(unittest.TestCase):
    def test_catalog_values(self):
        c = catalog("basic")
        self.assertEqual(c["game"], "battlecats")
        self.assertEqual(c["units"], {
            "swordsman": {"cost": 50, "hp": 90, "speed": 2, "base_damage": 10},
            "shield": {"cost": 100, "hp": 220, "speed": 1, "base_damage": 6},
            "archer": {"cost": 150, "hp": 65, "speed": 2, "base_damage": 12},
        })
        self.assertEqual(c["unit_limit"], 30)
        self.assertEqual(c["upgrade_income"], {"cost": 200, "step": 5, "cap": 30})
        self.assertEqual(c["money_cap"], 1000)
        self.assertEqual(c["income_every"], 5)
        self.assertEqual(c["lane_length"], 100)
        self.assertEqual(c["base_attack_every"], 5)
        self.assertEqual((c["max_ticks"], c["interval"]), (400, 5))

    def test_catalog_follows_scenario(self):
        self.assertEqual(catalog("short")["max_ticks"], 20)
        c = catalog(Scenario("x", max_ticks=77, interval=3))
        self.assertEqual((c["max_ticks"], c["interval"]), (77, 3))

    def test_costs_match_engine_judgement(self):
        c = catalog("basic")
        for unit, st in c["units"].items():
            act = {"action": "spawn", "unit": unit}
            ok = first_result(act, st["cost"])
            self.assertTrue(ok["valid"], unit)
            ng = first_result(act, st["cost"] - 1)
            self.assertEqual((ng["valid"], ng["reason"]), (False, "insufficient_money"), unit)
        cost = c["upgrade_income"]["cost"]
        self.assertTrue(first_result({"action": "upgrade_income"}, cost)["valid"])
        ng = first_result({"action": "upgrade_income"}, cost - 1)
        self.assertEqual((ng["valid"], ng["reason"]), (False, "insufficient_money"))

    def test_upgrade_income_step_matches_catalog(self):
        seen = []

        class Spy(Once):
            def decide(self, obs):
                seen.append(obs["income"])
                return super().decide(obs)
        c = catalog("basic")
        sc = Scenario("probe", seed=1, max_ticks=6, start_money=c["upgrade_income"]["cost"])
        run_match([Spy({"action": "upgrade_income"}), Once({"action": "wait"})], sc)
        self.assertEqual(seen[1] - seen[0], c["upgrade_income"]["step"])



def baseline_summary(summary):
    """記録時(契約 0.1)の版に揃えたサマリー。契約の版の更新(0.2: 列挙値の追加)は試合結果の変化ではない。

    揃える前に、モックのサマリーが現行の版(SCHEMA_VERSION)を名乗っていることを確かめる。
    """
    if summary.get("schema_version") != SCHEMA_VERSION:
        raise AssertionError(f"summary schema_version {summary.get('schema_version')!r} != {SCHEMA_VERSION!r}")
    return dict(summary, schema_version="0.1")


def fingerprint(r):
    return hashlib.sha256(json.dumps([r.events, r.states, baseline_summary(r.summary), r.actions],
                                     sort_keys=True).encode()).hexdigest()


# フック追加前のエンジンで記録した、フックなしボット同士の試合(events/states/summary/actions)の指紋
EXPECTED_FINGERPRINTS = {
    ("threshold", "basic"): "099dce11eef2d112e0c6799d3ae0b43fd387b0ab728d697468a1ff4ec44928fd",
    ("threshold", "short"): "2edd6642dbc949dcad5a6eb35d0bd9d412e5987450fa566008974dbce4e4f59e",
    ("threshold", "decisive"): "565e1f70e574e21b25a0a4477f7b3d14b8846878ac15e8e092c6b9b16d1f9184",
    ("random", "basic"): "1fe58602671bf2db986d5cb38fdd5ed96ff86069b55a7849ad33232a212469c1",
    ("random", "short"): "56fadf1069372d20bc16dc12012d95d7ff56104157ff8a4fe8c3aeed3b8f74fb",
    ("random", "decisive"): "07c872dcb0f3e03a4dd983342d47f37341832e5d9b5feaeb8b24c32962565b8c",
}


class HookBot:
    """フックをすべて持つテスト用ボット。stop_at 回目の判断で中断を求める。"""
    def __init__(self, actions, stop_at=None):
        self.actions = list(actions)
        self.stop_at = stop_at
        self.calls = []
        self.received = []
        self.decisions = 0

    def on_events(self, events):
        self.calls.append(("events", list(events)))
        self.received += events

    def decide(self, obs):
        self.decisions += 1
        self.calls.append(("decide", obs))
        return self.actions.pop(0) if self.actions else {"action": "wait"}

    def stop_requested(self):
        return self.stop_at is not None and self.decisions >= self.stop_at

    def on_action_result(self, result):
        self.calls.append(("result", result))
        self.received += result["events"]


class HookTests(unittest.TestCase):
    def test_bots_without_hooks_unchanged(self):
        for (policy, name), expected in EXPECTED_FINGERPRINTS.items():
            if policy == "threshold":
                bs = bots()
            else:
                bs = [AgentMock(RandomPolicy("battlecats", 1)), AgentMock(RandomPolicy("battlecats", 2))]
            r = run_match(bs, name)
            self.assertEqual(fingerprint(r), expected, (policy, name))
            self.assertIsNone(r.stopped_by)

    def test_hook_order_and_action_result(self):
        h = HookBot([{"action": "spawn", "unit": "swordsman"}, {"action": "spawn", "unit": "archer"},
                     {"action": "upgrade_income"}])
        r = run_match([h, AgentMock(FixedPolicy({"action": "wait"}))], "short")
        kinds = [c[0] for c in h.calls]
        self.assertEqual(kinds, ["events", "decide", "result"] * (len(kinds) // 3))
        self.assertEqual(len(kinds) // 3, sum(a["player"] == 0 for a in r.actions))
        results = [c[1] for c in h.calls if c[0] == "result"]
        first = results[0]
        self.assertEqual((first["tick"], first["player"], first["valid"], first["reason"]), (0, 0, True, "ok"))
        self.assertEqual(first["action"], {"action": "spawn", "unit": "swordsman"})
        self.assertEqual((first["money_before"], first["money_after"]), (150, 100))
        self.assertEqual([e["event"] for e in first["events"]], ["spawn"])
        second = results[1]  # 資金 110 で弓兵(150) → 資金不足
        self.assertEqual((second["valid"], second["reason"]), (False, "insufficient_money"))
        self.assertEqual(second["money_before"], second["money_after"])
        self.assertEqual([(e["event"], e["reason"]) for e in second["events"]], [("invalid_action", "insufficient_money")])
        for res, act in zip(results, [a for a in r.actions if a["player"] == 0]):
            self.assertEqual((res["tick"], res["action"], res["valid"], res["reason"]),
                             (act["tick"], act["action"], act["valid"], act["reason"]))

    def test_received_events_partition_engine_events(self):
        for name in ("short", "decisive"):
            hs = [HookBot([{"action": "spawn", "unit": "swordsman"}] * 100),
                  HookBot([{"action": "spawn", "unit": "shield"}, {"action": "bogus"}] * 50)]
            r = run_match(hs, name)
            for h in hs:
                self.assertTrue(h.received)
                self.assertEqual(h.received, r.events[:len(h.received)], name)
            # 先手は最後の判断の後、後手の行動とその後の進行のイベントを未受信のまま終わる
            self.assertLess(len(hs[0].received), len(r.events))

    def test_events_hook_delivers_opponent_events_before_decide(self):
        h = HookBot([])
        run_match([AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"})), h], "short")
        first_events = h.calls[0]
        self.assertEqual(first_events[0], "events")
        self.assertEqual([e["event"] for e in first_events[1]], ["spawn"])
        self.assertEqual(first_events[1][0]["player"], 0)

    def test_stop_requested_ends_match(self):
        h = HookBot([{"action": "spawn", "unit": "swordsman"}] * 10, stop_at=3)
        opp = HookBot([])
        r = run_match([h, opp], "basic")
        self.assertEqual(r.stopped_by, 0)
        self.assertEqual(sum(a["player"] == 0 for a in r.actions), 2)  # 3回目は処理されない
        self.assertEqual(sum(a["player"] == 1 for a in r.actions), 2)  # 同じtickの後手は判断しない
        self.assertEqual(r.summary["ticks"], 10)
        self.assertEqual(len([c for c in h.calls if c[0] == "result"]), 2)
        end = r.events[-1]
        self.assertEqual((end["event"], end["stopped_by"]), ("match_end", 0))
        self.assertEqual(r.states[-1]["tick"], r.summary["ticks"])
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_stop_by_second_player(self):
        h = HookBot([], stop_at=1)
        r = run_match([AgentMock(FixedPolicy({"action": "wait"})), h], "basic")
        self.assertEqual(r.stopped_by, 1)
        self.assertEqual([a["player"] for a in r.actions], [0])
        self.assertEqual(r.events[-1]["stopped_by"], 1)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_bot_error_in_decide_is_delivered_to_hooks(self):
        class Raiser(HookBot):
            def decide(self, obs):
                super().decide(obs)
                if self.decisions == 2:
                    raise RuntimeError("boom")
                return {"action": "spawn", "unit": "swordsman"}
        h = Raiser([])
        r = run_match([h, HookBot([])], "short")
        errs = [e for e in h.received if e["event"] == "bot_error"]
        self.assertEqual([(e["player"], e["tick"]) for e in errs], [(0, 5)])
        result = [c[1] for c in h.calls if c[0] == "result"][1]
        self.assertEqual([e["event"] for e in result["events"]], ["bot_error"])
        self.assertEqual(h.received, r.events[:len(h.received)])

    def test_normal_match_end_has_no_stopped_by(self):
        r = run_match(bots(), "short")
        self.assertNotIn("stopped_by", r.events[-1])


if __name__ == "__main__":
    unittest.main()
