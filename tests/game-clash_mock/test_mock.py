import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-clash/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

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


if __name__ == "__main__":
    unittest.main()
