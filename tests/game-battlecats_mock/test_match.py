"""段階実行の試合オブジェクト Match のテスト(にゃんこ型)。"""
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-battlecats/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, Faults, FixedPolicy, RandomPolicy, ThresholdPolicy  # noqa: E402
from battlecats_mock import Match, SCENARIOS, Scenario, run_match  # noqa: E402

WAIT = {"action": "wait"}


def fingerprint(r):
    return hashlib.sha256(json.dumps([r.events, r.states, r.summary, r.actions], sort_keys=True).encode()).hexdigest()


def drive(m, bots):
    """Match を手で回す: 判断点ごとに両陣営の観測 → 陣営0,1 の順に適用 → 1tick 進める。"""
    while not m.finished():
        if m.at_decision_point():
            obs = [m.observe(0), m.observe(1)]
            for p in (0, 1):
                m.open_decision(p)
                try:
                    action = bots[p].decide(obs[p])
                except Exception as e:
                    m.record_bot_error(p, e)
                    action = WAIT
                m.apply(p, action)
        m.advance()
    return m.finish()


def bot_pairs():
    yield "threshold", lambda: [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())]
    yield "random", lambda: [AgentMock(RandomPolicy("battlecats", 1)), AgentMock(RandomPolicy("battlecats", 2))]
    yield "faults", lambda: [
        AgentMock(FixedPolicy({"action": "spawn", "unit": "archer"}),
                  Faults(timeout_ticks={0, 5}, error_ticks={10}, invalid_ticks={15}, garbage_ticks={20})),
        AgentMock(FixedPolicy({"action": "spawn", "unit": "swordsman"}))]


def strip_cause(events):
    return [{k: val for k, val in e.items() if k != "cause"} for e in events]


class MatchStepTests(unittest.TestCase):
    def test_manual_drive_equals_run_match(self):
        for label, make in bot_pairs():
            for name in SCENARIOS:
                expected = run_match(make(), name)
                got = drive(Match(name), make())
                self.assertEqual(fingerprint(got), fingerprint(expected), (label, name))
                self.assertIsNone(got.stopped_by)

    def test_accepts_scenario_object(self):
        sc = Scenario("x", seed=5, max_ticks=30)
        m = Match(sc)
        self.assertIs(m.scenario, sc)
        self.assertEqual(m.tick, 0)
        self.assertEqual(m.events, [])

    def test_decision_points_follow_scenario_interval_only(self):
        sc = Scenario("iv", seed=1, max_ticks=20, interval=3)
        m = Match(sc)
        ticks = []
        while not m.finished():
            if m.at_decision_point():
                ticks.append(m.tick)
                m.apply(0, WAIT)
                self.assertTrue(m.at_decision_point())  # 後手がまだ
                m.apply(1, WAIT)
                self.assertFalse(m.at_decision_point())  # 両陣営適用済み
            m.advance()
        self.assertEqual(ticks, list(range(0, 20, 3)))
        self.assertFalse(m.at_decision_point())
        r = m.finish()
        self.assertEqual([a["tick"] for a in r.actions], [t for t in ticks for _ in (0, 1)])

    def test_apply_returns_action_result(self):
        m = Match(Scenario("p", seed=1, max_ticks=10))
        m.open_decision(0)
        res = m.apply(0, {"action": "spawn", "unit": "swordsman"})
        self.assertEqual((res["tick"], res["player"], res["valid"], res["reason"]), (0, 0, True, "ok"))
        self.assertEqual(res["action"], {"action": "spawn", "unit": "swordsman"})
        self.assertEqual((res["money_before"], res["money_after"], res["action_seq"]), (150, 100, 0))
        self.assertEqual([e["event"] for e in res["events"]], ["spawn"])
        m.open_decision(1)
        m.record_bot_error(1, ValueError("x" * 300))
        res = m.apply(1, WAIT)
        self.assertEqual(res["action_seq"], 1)
        self.assertEqual([e["event"] for e in res["events"]], ["bot_error"])
        self.assertEqual(res["events"][0]["error"], "ValueError: " + "x" * 200)

    def test_apply_without_open_decision_uses_events_from_apply(self):
        m = Match(Scenario("p", seed=1, max_ticks=10))
        m.apply(0, {"action": "bogus"})
        res = m.apply(1, {"action": "spawn", "unit": "swordsman"})
        self.assertEqual([e["event"] for e in res["events"]], ["spawn"])

    def test_advance_returns_tick_events_and_snapshots(self):
        sc = Scenario("adv", seed=1, max_ticks=60, base_hp=1000)
        m = Match(sc)
        seen = []
        while not m.finished():
            if m.at_decision_point():
                m.apply(0, {"action": "spawn", "unit": "swordsman"} if m.tick == 0 else WAIT)
                m.apply(1, WAIT)
            n = len(m.events)
            out = m.advance()
            self.assertEqual(out, m.events[n:])
            seen += out
        self.assertTrue(any(e["event"] == "base_hit" for e in seen))
        r = m.finish()
        self.assertEqual([s["tick"] for s in r.states], list(range(0, 61, 10)))

    def test_external_abort_marks_match_end(self):
        m = Match("basic")
        for _ in range(7):
            if m.at_decision_point():
                m.apply(0, WAIT)
                m.apply(1, WAIT)
            m.advance()
        self.assertFalse(m.finished())
        m.stop(None)
        self.assertTrue(m.finished())
        self.assertFalse(m.at_decision_point())
        r = m.finish()
        end = r.events[-1]
        self.assertEqual(end["event"], "match_end")
        self.assertIs(end["aborted"], True)
        self.assertNotIn("stopped_by", end)
        self.assertIsNone(r.stopped_by)
        self.assertEqual(r.summary["ticks"], 7)
        self.assertEqual(r.states[-1]["tick"], 7)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_stop_by_player_matches_run_match_shape(self):
        m = Match("basic")
        m.stop(1)
        r = m.finish()
        self.assertEqual(r.stopped_by, 1)
        self.assertEqual(r.events[-1]["stopped_by"], 1)
        self.assertNotIn("aborted", r.events[-1])

    def test_finish_is_idempotent(self):
        m = Match("short")
        r1 = drive(m, [AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())])
        n_events, n_states = len(r1.events), len(r1.states)
        r2 = m.finish()
        self.assertEqual(fingerprint(r1), fingerprint(r2))
        self.assertEqual((len(m.events), len(r2.states)), (n_events, n_states))
        self.assertEqual(sum(e["event"] == "match_end" for e in m.events), 1)

    def test_apply_outside_decision_point_rejected(self):
        m = Match("short")
        m.apply(0, WAIT)
        with self.assertRaises(RuntimeError):
            m.apply(0, WAIT)  # 同じ tick・同じ陣営に2回
        m.apply(1, WAIT)
        m.advance()
        with self.assertRaises(RuntimeError):
            m.apply(0, WAIT)  # tick 1 は判断点ではない



class Script:
    """tick ごとに決めた行動を返すボット(無い tick は待機)。値が例外なら送出する。"""
    def __init__(self, plan, default=WAIT):
        self.plan, self.default = plan, default

    def decide(self, obs):
        a = self.plan.get(obs["tick"], self.default)
        if isinstance(a, BaseException):
            raise a
        return a


def prov_bots():
    return [Script({5: RuntimeError("boom"), 10: {"action": "bogus"}}, {"action": "spawn", "unit": "swordsman"}),
            Script({0: {"action": "upgrade_income"}, 5: {"action": "spawn", "unit": "archer"}})]


PROV_SC = Scenario("prov", seed=4, max_ticks=200, start_money=250, base_hp=60)


class ProvenanceTests(unittest.TestCase):
    def run_both(self, sc, make):
        return drive(Match(sc), make()), drive(Match(sc, provenance=True), make())

    def test_off_by_default_and_stripped_output_identical(self):
        cases = [(PROV_SC, prov_bots)] + [(name, make) for _, make in bot_pairs() for name in SCENARIOS]
        for sc, make in cases:
            off, on = self.run_both(sc, make)
            self.assertTrue(all("cause" not in e for e in off.events))
            self.assertTrue(all("cause" in e for e in on.events))
            self.assertEqual(strip_cause(on.events), off.events)
            self.assertEqual((on.states, on.summary, on.actions), (off.states, off.summary, off.actions))
        self.assertTrue(all("cause" not in e for e in run_match(prov_bots(), PROV_SC).events))

    def test_decision_events_carry_action_seq(self):
        r = drive(Match(PROV_SC, provenance=True), prov_bots())
        kinds = set()
        for e in r.events:
            c = e["cause"]
            if e["event"] in ("spawn", "upgrade_income", "invalid_action", "bot_error"):
                kinds.add(e["event"])
                act = r.actions[c["action_seq"]]
                self.assertEqual((act["tick"], act["player"]), (e["tick"], e["player"]), e)
                if e["event"] == "spawn":
                    self.assertEqual(c, {"action_seq": c["action_seq"], "unit_id": e["id"]})
                    self.assertEqual(act["action"], {"action": "spawn", "unit": e["unit"]})
                elif e["event"] == "upgrade_income":
                    self.assertEqual(c, {"action_seq": c["action_seq"]})
                    self.assertEqual(act["action"], {"action": "upgrade_income"})
                elif e["event"] == "invalid_action":
                    self.assertEqual(c, {"action_seq": c["action_seq"]})
                    self.assertEqual((act["valid"], act["reason"]), (False, e["reason"]))
                else:
                    self.assertEqual(c, {"action_seq": c["action_seq"]})
                    self.assertEqual(act["action"], WAIT)
        self.assertEqual(kinds, {"spawn", "upgrade_income", "invalid_action", "bot_error"})

    def test_apply_result_events_share_its_action_seq(self):
        m = Match(PROV_SC, provenance=True)
        bs = prov_bots()
        while not m.finished():
            if m.at_decision_point():
                obs = [m.observe(0), m.observe(1)]
                for p in (0, 1):
                    m.open_decision(p)
                    try:
                        a = bs[p].decide(obs[p])
                    except Exception as e:
                        m.record_bot_error(p, e)
                        a = WAIT
                    res = m.apply(p, a)
                    for e in res["events"]:
                        self.assertEqual(e["cause"]["action_seq"], res["action_seq"], e)
            m.advance()
        m.finish()

    def test_base_hit_links_to_spawning_action_and_unit(self):
        r = drive(Match(PROV_SC, provenance=True), prov_bots())
        spawned = {e["id"]: e for e in r.events if e["event"] == "spawn"}
        hits = [e for e in r.events if e["event"] == "base_hit"]
        self.assertTrue(hits)
        for e in hits:
            uid = e["cause"]["unit_id"]
            sp = spawned[uid]
            self.assertEqual(e["cause"], {"action_seq": sp["cause"]["action_seq"], "unit_id": uid})
            self.assertEqual(sp["player"], e["player"])
            self.assertGreater(e["tick"], sp["tick"])

    def test_match_end_has_no_origin(self):
        for stop in (False, True):
            m = Match(PROV_SC, provenance=True)
            if stop:
                m.stop(None)
                r = m.finish()
            else:
                r = drive(m, prov_bots())
            self.assertEqual(r.events[-1]["event"], "match_end")
            self.assertEqual(r.events[-1]["cause"], {"action_seq": None})

    def test_origin_not_exposed_in_state_or_observation(self):
        m = Match(PROV_SC, provenance=True)
        bs = prov_bots()
        observed = []
        while not m.finished():
            if m.at_decision_point():
                obs = [m.observe(0), m.observe(1)]
                observed += obs
                for p in (0, 1):
                    try:
                        a = bs[p].decide(obs[p])
                    except Exception:
                        a = WAIT
                    m.apply(p, a)
            m.advance()
        r = m.finish()
        for o in observed:
            self.assertEqual(v.validate_observation(o), [])
            for u in o["my_units"] + o["enemy_units"]:
                self.assertEqual(set(u), {"id", "type", "position", "hp"})
        for st in r.states:
            for u in st["units"]:
                self.assertEqual(set(u), {"id", "owner", "type", "position", "hp"})

    def test_replay_with_cause_passes_contract(self):
        for sc in [PROV_SC] + list(SCENARIOS):
            r = drive(Match(sc, provenance=True), prov_bots())
            self.assertEqual(v.validate_replay(r.replay()), [], sc)
            for e in r.events:
                self.assertEqual(v.validate_event(e), [], e)


class AfterFinishTests(unittest.TestCase):
    def test_early_finish_freezes_match(self):
        m = Match("basic")
        r = m.finish()  # 判断点(tick 0)で早めに終える
        n_events, n_states, n_actions = len(r.events), len(r.states), len(r.actions)
        self.assertTrue(m.finished())
        self.assertFalse(m.at_decision_point())
        with self.assertRaises(RuntimeError):
            m.apply(0, {"action": "wait"})
        self.assertEqual(m.advance(), [])
        self.assertEqual(m.tick, 0)
        self.assertEqual((len(r.events), len(r.states), len(r.actions)), (n_events, n_states, n_actions))
        self.assertEqual(r.events[-1]["event"], "match_end")
        self.assertIs(m.finish(), r)



class NegativeSeedTests(unittest.TestCase):
    """負のシード(play-console の --seed -1 など)でも、リプレイが契約に適合する。"""

    def test_replay_with_negative_seed(self):
        sc = Scenario("short", seed=-1, max_ticks=20)
        r = run_match([AgentMock(ThresholdPolicy()), AgentMock(ThresholdPolicy())], sc)
        lines = r.replay()
        self.assertEqual(lines[0]["seed"], -1)
        self.assertEqual(lines[-1]["seed"], -1)
        self.assertEqual(v.validate_replay(lines), [])


if __name__ == "__main__":
    unittest.main()
