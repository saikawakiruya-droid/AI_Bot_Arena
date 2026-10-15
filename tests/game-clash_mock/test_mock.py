import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-clash/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import SCHEMA_VERSION  # noqa: E402
from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, Faults, ClashScriptPolicy, FixedPolicy, RandomPolicy  # noqa: E402
from clash_mock import run_match, SCENARIOS, Scenario, catalog  # noqa: E402


def scripted():
    return [AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())]


class ClashMockTests(unittest.TestCase):
    def test_outputs_conform_to_contract(self):
        for name in SCENARIOS:
            r = run_match(scripted(), name)
            self.assertEqual(v.validate_replay(r.replay()), [], name)

    def test_observations_conform(self):
        seen = []

        class Spy:
            def decide(self, obs):
                seen.append(obs)
                return {"action": "wait"}
        run_match([Spy(), Spy()], "short")
        for o in seen:
            self.assertEqual(v.validate_observation(o, "clash"), [], o)

    def test_deterministic(self):
        self.assertEqual(run_match(scripted(), "basic").events, run_match(scripted(), "basic").events)

    def test_all_action_kinds_work(self):
        script = iter([  # 初期資金 200: upgrade 50 → mine 80 → train 30 → deploy
            {"action": "upgrade", "building_id": 1},
            {"action": "build", "building": "mine", "x": 2, "y": 1},
            {"action": "train", "unit": "soldier"},
            {"action": "deploy", "unit": "soldier", "x": 9, "y": 5},
        ])

        class Scripted:
            def decide(self, obs):
                return next(script, {"action": "wait"})
        r = run_match([Scripted(), AgentMock(FixedPolicy({"action": "wait"}))], "basic")
        kinds = {e["event"] for e in r.events}
        self.assertTrue({"build", "upgrade", "train", "deploy"} <= kinds, kinds)

    def test_invalid_actions(self):
        script = iter([
            {"action": "build", "building": "tower", "x": 18, "y": 1},   # 相手側 → out_of_bounds
            {"action": "build", "building": "tower", "x": 1, "y": 6},    # タウンホール位置 → occupied
            {"action": "deploy", "unit": "soldier", "x": 1, "y": 1},     # 訓練なし → no_trained_unit
            {"action": "upgrade", "building_id": 999},                   # not_found
            {"action": "build", "building": "castle", "x": 1, "y": 1},   # unknown_building
        ])

        class Scripted:
            def decide(self, obs):
                return next(script, {"action": "wait"})
        r = run_match([Scripted(), AgentMock(FixedPolicy({"action": "wait"}))], "basic")
        reasons = [e["reason"] for e in r.events if e["event"] == "invalid_action"]
        self.assertEqual(reasons, ["out_of_bounds", "occupied", "no_trained_unit", "not_found", "unknown_building"])

    def test_fault_injection(self):
        a = AgentMock(ClashScriptPolicy(), Faults(timeout_ticks={0}, error_ticks={5}))
        r = run_match([a, AgentMock(ClashScriptPolicy())], "short")
        self.assertEqual(sum(e["event"] == "bot_error" for e in r.events), 2)

    def test_random_agents_never_break_contract(self):
        r = run_match([AgentMock(RandomPolicy("clash", 1)), AgentMock(RandomPolicy("clash", 2))], "basic")
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_town_hall_destroyed_ends_match(self):
        # 先手が大量に出撃して後手のタウンホールを落とす(後手は何もしない)
        class Rusher:
            def __init__(self):
                self.n = 0

            def decide(self, obs):
                self.n += 1
                if obs["trained"] > 0:
                    return {"action": "deploy", "unit": "soldier", "x": 17, "y": 6}
                return {"action": "train", "unit": "soldier"}
        from clash_mock import Scenario
        sc = Scenario("rush", seed=1, max_ticks=600, interval=1, start_money=1000)
        r = run_match([Rusher(), AgentMock(FixedPolicy({"action": "wait"}))], sc)
        self.assertEqual(r.summary["winner"], 0)
        self.assertEqual(r.summary["destruction_pct"][1] > 0, True)



class Once:
    """最初の判断だけ指定の行動、以降は待機するボット。"""
    def __init__(self, action):
        self.action = action

    def decide(self, obs):
        a, self.action = self.action, {"action": "wait"}
        return a


def first_result(action, player=0, money=200, **kw):
    sc = Scenario("probe", seed=1, max_ticks=1, start_money=money, **kw)
    bs = [Once({"action": "wait"}), Once({"action": "wait"})]
    bs[player] = Once(action)
    r = run_match(bs, sc)
    return next(a for a in r.actions if a["player"] == player), r


class CatalogTests(unittest.TestCase):
    def test_catalog_values(self):
        c = catalog("basic")
        self.assertEqual(c["game"], "clash")
        self.assertEqual(c["buildings"], {"tower": {"hp": 150, "cost": 100}, "mine": {"hp": 100, "cost": 80},
                                          "wall": {"hp": 60, "cost": 20}})
        self.assertEqual(c["town_hall_hp"], 300)
        self.assertEqual(c["units"], {"soldier": {"hp": 40, "damage": 4, "range": 1, "train_cost": 30},
                                      "archer": {"hp": 25, "damage": 3, "range": 3, "train_cost": 60}})
        self.assertEqual(c["upgrade"], {"cost_per_level": 50, "max_level": 3, "hp_gain": 20})
        self.assertEqual(c["mine_income"], 5)
        self.assertEqual(c["tower"], {"damage": 8, "range": 3, "every": 2})
        self.assertEqual(c["map"], {"width": 20, "height": 12})
        self.assertEqual(c["build_x_range"], [[0, 9], [10, 19]])
        self.assertEqual((c["money_cap"], c["income_every"]), (1000, 5))
        self.assertEqual((c["max_ticks"], c["interval"]), (300, 5))

    def test_catalog_follows_scenario(self):
        c = catalog("wide")
        self.assertEqual(c["map"], {"width": 30, "height": 16})
        self.assertEqual(c["build_x_range"], [[0, 14], [15, 29]])
        self.assertEqual(catalog("short")["max_ticks"], 20)
        c = catalog(Scenario("x", width=11, max_ticks=50, interval=2))
        self.assertEqual(c["build_x_range"], [[0, 4], [5, 10]])
        self.assertEqual((c["max_ticks"], c["interval"]), (50, 2))

    def test_build_range_boundaries_match_engine(self):
        for name in ("basic", "wide"):
            sc = SCENARIOS[name]
            c = catalog(name)
            for p, (x0, x1) in enumerate(c["build_x_range"]):
                for x in (x0, x1):
                    res, _ = first_result({"action": "build", "building": "mine", "x": x, "y": 1}, p,
                                          width=sc.width, height=sc.height)
                    self.assertTrue(res["valid"], (name, p, x, res))
                for x in (x0 - 1, x1 + 1):
                    res, _ = first_result({"action": "build", "building": "mine", "x": x, "y": 1}, p,
                                          width=sc.width, height=sc.height)
                    self.assertEqual(res["reason"], "out_of_bounds", (name, p, x))

    def test_costs_match_engine_judgement(self):
        c = catalog("basic")
        for kind, st in c["buildings"].items():
            act = {"action": "build", "building": kind, "x": 2, "y": 1}
            self.assertTrue(first_result(act, money=st["cost"])[0]["valid"], kind)
            self.assertEqual(first_result(act, money=st["cost"] - 1)[0]["reason"], "insufficient_money", kind)
        for unit, st in c["units"].items():
            act = {"action": "train", "unit": unit}
            self.assertTrue(first_result(act, money=st["train_cost"])[0]["valid"], unit)
            self.assertEqual(first_result(act, money=st["train_cost"] - 1)[0]["reason"], "insufficient_money")
        cost = c["upgrade"]["cost_per_level"] * 1  # タウンホール(id 1)はレベル1
        act = {"action": "upgrade", "building_id": 1}
        res, r = first_result(act, money=cost)
        self.assertTrue(res["valid"])
        th = next(b for b in r.states[-1]["buildings"] if b["id"] == 1)
        self.assertEqual(th["hp"], c["town_hall_hp"] + c["upgrade"]["hp_gain"])
        self.assertEqual(first_result(act, money=cost - 1)[0]["reason"], "insufficient_money")

    def test_upgrade_cost_per_level_and_max_level(self):
        c = catalog("basic")
        per, top = c["upgrade"]["cost_per_level"], c["upgrade"]["max_level"]
        seen = []

        class Upgrader:
            def decide(self, obs):
                seen.append(obs["money"])
                return {"action": "upgrade", "building_id": 1}
        start = sum(per * lv for lv in range(1, top))
        sc = Scenario("probe", seed=1, max_ticks=11, interval=1, start_money=start)
        r = run_match([Upgrader(), Once({"action": "wait"})], sc)
        mine = [a for a in r.actions if a["player"] == 0]
        self.assertEqual([a["valid"] for a in mine[:top]], [True] * (top - 1) + [False])
        self.assertEqual(mine[top - 1]["reason"], "max_level")
        self.assertEqual(seen[0] - seen[1], per * 1)
        self.assertEqual(seen[1] - seen[2], per * 2)

    def test_mine_income_matches_catalog(self):
        seen = []

        class Spy(Once):
            def decide(self, obs):
                seen.append(obs["income"])
                return super().decide(obs)
        sc = Scenario("probe", seed=1, max_ticks=6)
        run_match([Spy({"action": "build", "building": "mine", "x": 2, "y": 1}), Once({"action": "wait"})], sc)
        self.assertEqual(seen[1] - seen[0], catalog("basic")["mine_income"])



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
    ("script", "basic"): "ad8c96617a392a31c6db7a239ea916a9fc25740197c210957b1520046bae7aa5",
    ("script", "short"): "c8460fbe9f41378a5bd0a710465d5c81ea3bc2613d8f276845ee105318e79ae5",
    ("script", "wide"): "6bdd7d652a552707a4c7167bbd969e95d9a18784038b1ff9b5ea90d06693a3a9",
    ("random", "basic"): "b0d8cf068a993951ef971dfea7e43e194fe113019a603a9e4000ce19d655e34d",
    ("random", "short"): "3eb702a2d8dfac5e8753fe548f029b165d02ef1b9da18578a2e26177a365fa87",
    ("random", "wide"): "831d3a0e4ce3f115edab20f1f7b6543f65f56f7ad33b82dfd7cd2dc6386a10f9",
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
            if policy == "script":
                bs = scripted()
            else:
                bs = [AgentMock(RandomPolicy("clash", 1)), AgentMock(RandomPolicy("clash", 2))]
            r = run_match(bs, name)
            self.assertEqual(fingerprint(r), expected, (policy, name))
            self.assertIsNone(r.stopped_by)

    def test_hook_order_and_action_result(self):
        h = HookBot([{"action": "train", "unit": "soldier"},
                     {"action": "build", "building": "tower", "x": 18, "y": 1},
                     {"action": "build", "building": "mine", "x": 2, "y": 1}])
        r = run_match([h, AgentMock(FixedPolicy({"action": "wait"}))], "short")
        kinds = [c[0] for c in h.calls]
        self.assertEqual(kinds, ["events", "decide", "result"] * (len(kinds) // 3))
        self.assertEqual(len(kinds) // 3, sum(a["player"] == 0 for a in r.actions))
        results = [c[1] for c in h.calls if c[0] == "result"]
        first = results[0]
        self.assertEqual((first["tick"], first["player"], first["valid"], first["reason"]), (0, 0, True, "ok"))
        self.assertEqual(first["action"], {"action": "train", "unit": "soldier"})
        self.assertEqual((first["money_before"], first["money_after"]), (200, 170))
        self.assertEqual([e["event"] for e in first["events"]], ["train"])
        second = results[1]
        self.assertEqual((second["valid"], second["reason"]), (False, "out_of_bounds"))
        self.assertEqual(second["money_before"], second["money_after"])
        self.assertEqual([(e["event"], e["reason"]) for e in second["events"]], [("invalid_action", "out_of_bounds")])
        third = results[2]
        self.assertEqual((third["money_before"] - third["money_after"], third["events"][0]["event"]), (80, "build"))
        for res, act in zip(results, [a for a in r.actions if a["player"] == 0]):
            self.assertEqual((res["tick"], res["action"], res["valid"], res["reason"]),
                             (act["tick"], act["action"], act["valid"], act["reason"]))

    def test_received_events_partition_engine_events(self):
        for name in ("short", "basic"):
            hs = [HookBot([{"action": "train", "unit": "soldier"},
                           {"action": "deploy", "unit": "soldier", "x": 17, "y": 6}] * 30),
                  HookBot([{"action": "build", "building": "tower", "x": 16, "y": 6}, {"action": "bogus"},
                           {"action": "train", "unit": "archer"},
                           {"action": "deploy", "unit": "archer", "x": 3, "y": 6}] * 15)]
            r = run_match(hs, name)
            for h in hs:
                self.assertTrue(h.received)
                self.assertEqual(h.received, r.events[:len(h.received)], name)
            self.assertLess(len(hs[0].received), len(r.events))

    def test_events_hook_delivers_opponent_events_before_decide(self):
        h = HookBot([])
        run_match([Once({"action": "train", "unit": "soldier"}), h], "short")
        self.assertEqual(h.calls[0][0], "events")
        self.assertEqual([(e["event"], e["player"]) for e in h.calls[0][1]], [("train", 0)])

    def test_stop_requested_ends_match(self):
        h = HookBot([{"action": "train", "unit": "soldier"}] * 10, stop_at=3)
        opp = HookBot([])
        r = run_match([h, opp], "basic")
        self.assertEqual(r.stopped_by, 0)
        self.assertEqual(sum(a["player"] == 0 for a in r.actions), 2)
        self.assertEqual(sum(a["player"] == 1 for a in r.actions), 2)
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
                return {"action": "train", "unit": "soldier"}
        h = Raiser([])
        r = run_match([h, HookBot([])], "short")
        errs = [e for e in h.received if e["event"] == "bot_error"]
        self.assertEqual([(e["player"], e["tick"]) for e in errs], [(0, 5)])
        result = [c[1] for c in h.calls if c[0] == "result"][1]
        self.assertEqual([e["event"] for e in result["events"]], ["bot_error"])
        self.assertEqual(h.received, r.events[:len(h.received)])

    def test_normal_match_end_has_no_stopped_by(self):
        r = run_match(scripted(), "short")
        self.assertNotIn("stopped_by", r.events[-1])


if __name__ == "__main__":
    unittest.main()
