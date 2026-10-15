"""clash_mock.Match(段階実行の試合オブジェクト)のテスト。"""
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-clash/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, ClashScriptPolicy, RandomPolicy  # noqa: E402
from clash_mock import Match, MatchResult, Scenario, SCENARIOS, run_match  # noqa: E402


def fingerprint(r):
    return hashlib.sha256(json.dumps([r.events, r.states, r.summary, r.actions], sort_keys=True).encode()).hexdigest()


def bots(policy):
    if policy == "script":
        return [AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())]
    return [AgentMock(RandomPolicy("clash", 1)), AgentMock(RandomPolicy("clash", 2))]


def drive(m, bs):
    """フックなしのボットで Match を手で回す。"""
    while not m.finished():
        if m.at_decision_point():
            obs = [m.observe(0), m.observe(1)]
            for p in (0, 1):
                m.open_decision(p)
                try:
                    action = bs[p].decide(obs[p])
                except Exception as e:  # noqa: BLE001
                    m.record_bot_error(p, e)
                    action = {"action": "wait"}
                m.apply(p, action)
        m.advance()
    return m.finish()


class Wait:
    def decide(self, obs):
        return {"action": "wait"}


class MatchTests(unittest.TestCase):
    def test_manual_drive_equals_run_match(self):
        for policy in ("script", "random"):
            for name in SCENARIOS:
                expected = run_match(bots(policy), name)
                got = drive(Match(name), bots(policy))
                self.assertIsInstance(got, MatchResult)
                self.assertEqual(fingerprint(got), fingerprint(expected), (policy, name))
                self.assertIsNone(got.stopped_by)

    def test_accepts_scenario_object(self):
        sc = Scenario("probe", max_ticks=7)
        m = Match(sc)
        self.assertIs(m.scenario, sc)
        self.assertEqual(m.tick, 0)
        r = drive(m, [Wait(), Wait()])
        self.assertEqual(r.summary["ticks"], 7)

    def test_decision_points_follow_scenario_interval(self):
        for interval in (1, 3, 5):
            m = Match(Scenario("probe", max_ticks=20, interval=interval))
            ticks = []
            while not m.finished():
                if m.at_decision_point():
                    ticks.append(m.tick)
                    m.apply(0, {"action": "wait"})
                    self.assertTrue(m.at_decision_point())  # 陣営1 がまだ
                    m.apply(1, {"action": "wait"})
                    self.assertFalse(m.at_decision_point())  # 同じ tick では判断済み
                m.advance()
            self.assertEqual(ticks, list(range(0, 20, interval)), interval)
            self.assertFalse(m.at_decision_point())

    def test_apply_returns_action_result(self):
        m = Match("short")
        m.open_decision(0)
        res = m.apply(0, {"action": "train", "unit": "soldier"})
        self.assertEqual((res["tick"], res["player"], res["valid"], res["reason"], res["action_seq"]),
                         (0, 0, True, "ok", 0))
        self.assertEqual((res["money_before"], res["money_after"]), (200, 170))
        self.assertEqual([e["event"] for e in res["events"]], ["train"])
        m.open_decision(1)
        m.record_bot_error(1, ValueError("x" * 300))
        res = m.apply(1, {"action": "wait"})
        self.assertEqual(res["action_seq"], 1)
        self.assertEqual([e["event"] for e in res["events"]], ["bot_error"])
        self.assertEqual(res["events"][0]["error"], "ValueError: " + "x" * 200)
        # open_decision なしなら apply 直前からのイベント
        m2 = Match("short")
        res = m2.apply(0, {"action": "bogus"})
        self.assertEqual([e["event"] for e in res["events"]], ["invalid_action"])
        self.assertEqual(res["action_seq"], 0)

    def test_advance_returns_tick_events_and_snapshots(self):
        m = Match(Scenario("probe", max_ticks=30, state_interval=10))
        m.apply(0, {"action": "train", "unit": "soldier"})
        m.apply(1, {"action": "wait"})
        n = len(m.events)
        for _ in range(10):
            got = m.advance()
            self.assertEqual(got, m.events[n:])
            n = len(m.events)
        self.assertEqual(m.tick, 10)
        r = m.finish()
        self.assertEqual([s["tick"] for s in r.states], [0, 10])

    def test_apply_outside_decision_point_raises(self):
        m = Match("short")
        m.apply(0, {"action": "wait"})
        with self.assertRaises(RuntimeError):
            m.apply(0, {"action": "wait"})  # 同じ tick・同じ陣営の2回目
        m.apply(1, {"action": "wait"})
        m.advance()
        with self.assertRaises(RuntimeError):
            m.apply(0, {"action": "wait"})  # 判断点ではない tick
        self.assertEqual(len(m.finish().actions), 2)
        with self.assertRaises(RuntimeError):
            m.apply(0, {"action": "wait"})  # 終了後

    def test_external_stop(self):
        m = Match("basic")
        for _ in range(3):
            m.advance()
        m.stop(None)
        self.assertTrue(m.finished())
        self.assertFalse(m.at_decision_point())
        r = m.finish()
        self.assertIsNone(r.stopped_by)
        end = r.events[-1]
        self.assertEqual(end["event"], "match_end")
        self.assertTrue(end["aborted"])
        self.assertNotIn("stopped_by", end)
        self.assertEqual(r.summary["ticks"], 3)
        self.assertEqual(r.states[-1]["tick"], 3)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_stop_by_player(self):
        m = Match("basic")
        m.stop(1)
        r = m.finish()
        self.assertEqual(r.stopped_by, 1)
        self.assertEqual(r.events[-1]["stopped_by"], 1)
        self.assertNotIn("aborted", r.events[-1])

    def test_finish_is_idempotent(self):
        m = Match("short")
        r1 = drive(m, [Wait(), Wait()])
        n = len(m.events)
        r2 = m.finish()
        self.assertEqual(len(m.events), n)
        self.assertEqual(fingerprint(r1), fingerprint(r2))
        self.assertEqual(sum(e["event"] == "match_end" for e in r2.events), 1)



class Scripted:
    """手順どおりに行動し、"raise" で例外を出すボット。"""
    def __init__(self, steps):
        self.steps = list(steps)

    def decide(self, obs):
        step = self.steps.pop(0) if self.steps else {"action": "wait"}
        if step == "raise":
            raise RuntimeError("boom")
        return step


def causal_match(provenance=True):
    p0 = [{"action": "build", "building": "tower", "x": 8, "y": 6},
          {"action": "build", "building": "wall", "x": 9, "y": 2},
          {"action": "upgrade", "building_id": 3},
          {"action": "bogus"}]
    p1 = [{"action": "train", "unit": "soldier"},
          {"action": "deploy", "unit": "soldier", "x": 10, "y": 2},
          {"action": "train", "unit": "soldier"},
          {"action": "deploy", "unit": "soldier", "x": 12, "y": 6},
          "raise"]
    m = Match(Scenario("causal", max_ticks=60), provenance=provenance)
    return m, drive(m, [Scripted(p0), Scripted(p1)])


def strip(events):
    return [{k: x for k, x in e.items() if k != "cause"} for e in events]


class ProvenanceTests(unittest.TestCase):
    def test_off_by_default(self):
        for m in (Match("short"), Match("short", provenance=False)):
            r = drive(m, bots("script"))
            self.assertFalse(any("cause" in e for e in r.events))
        r = run_match(bots("script"), "short")
        self.assertFalse(any("cause" in e for e in r.events))

    def test_every_event_has_cause_when_on(self):
        _, r = causal_match()
        self.assertTrue(all("cause" in e for e in r.events))
        self.assertEqual(r.events[-1]["event"], "match_end")
        self.assertEqual(r.events[-1]["cause"], {"action_seq": None})

    def test_decision_events_carry_their_action_seq(self):
        _, r = causal_match()
        kinds = set()
        for e in r.events:
            if e["event"] not in ("build", "upgrade", "train", "deploy", "invalid_action", "bot_error"):
                continue
            kinds.add(e["event"])
            seq = e["cause"]["action_seq"]
            act = r.actions[seq]
            self.assertEqual((act["tick"], act["player"]), (e["tick"], e["player"]), e)
            if e["event"] == "invalid_action":
                self.assertFalse(act["valid"])
            elif e["event"] == "bot_error":
                self.assertEqual(act["action"], {"action": "wait"})
            else:
                self.assertEqual(act["action"]["action"], e["event"])
            if e["event"] in ("build", "upgrade"):
                self.assertEqual(e["cause"], {"action_seq": seq, "building_id": e["id"]})
            elif e["event"] == "deploy":
                self.assertEqual(e["cause"], {"action_seq": seq, "unit_id": e["id"]})
            else:
                self.assertEqual(e["cause"], {"action_seq": seq})
        self.assertEqual(kinds, {"build", "upgrade", "train", "deploy", "invalid_action", "bot_error"})

    def test_later_events_link_to_origin_action(self):
        _, r = causal_match()
        deployed = {e["id"]: e["cause"]["action_seq"] for e in r.events if e["event"] == "deploy"}
        built = {e["id"]: (e["cause"]["action_seq"], e["building"]) for e in r.events if e["event"] == "build"}
        unit_owner = {e["id"]: e["player"] for e in r.events if e["event"] == "deploy"}
        seen = set()
        for e in r.events:
            c = e["cause"]
            if e["event"] == "hit" and e["target_id"] in deployed:  # 塔がユニットを攻撃
                seen.add("tower_hit")
                bid = c["building_id"]
                self.assertEqual(c, {"action_seq": built[bid][0], "building_id": bid})
                self.assertEqual(built[bid][1], "tower")
            elif e["event"] in ("hit", "destroyed"):  # ユニットが建物を攻撃・破壊
                seen.add("unit_" + e["event"])
                uid = c["unit_id"]
                self.assertEqual(c, {"action_seq": deployed[uid], "unit_id": uid})
                self.assertEqual(unit_owner[uid], e["player"])
            elif e["event"] == "death":
                seen.add("death")
                uid = c["unit_id"]
                self.assertEqual(c, {"action_seq": deployed[uid], "unit_id": uid})
                self.assertEqual(unit_owner[uid], e["player"])
                later = [s for s in r.states if s["tick"] >= e["tick"]]
                self.assertTrue(all(uid not in [u["id"] for u in s["units"]] for s in later))
        self.assertEqual(seen, {"tower_hit", "unit_hit", "unit_destroyed", "death"})

    def test_initial_town_halls_have_no_origin(self):
        m = Match("short", provenance=True)
        halls = [b for b in m._arena.buildings if b["type"] == "town_hall"]
        self.assertEqual(len(halls), 2)
        self.assertTrue(all(b["origin"] is None for b in halls))

    def test_stripping_cause_equals_provenance_off(self):
        on, off = causal_match(True)[1], causal_match(False)[1]
        self.assertEqual(strip(on.events), off.events)
        self.assertEqual((on.states, on.summary, on.actions), (off.states, off.summary, off.actions))
        for policy in ("script", "random"):
            for name in SCENARIOS:
                on = drive(Match(name, provenance=True), bots(policy))
                off = run_match(bots(policy), name)
                self.assertEqual(strip(on.events), off.events, (policy, name))
                self.assertEqual((on.states, on.summary, on.actions), (off.states, off.summary, off.actions))

    def test_stop_match_end_cause(self):
        for who in (0, None):
            m = Match("basic", provenance=True)
            m.stop(who)
            self.assertEqual(m.finish().events[-1]["cause"], {"action_seq": None})

    def test_replay_with_cause_conforms(self):
        _, r = causal_match()
        self.assertEqual(v.validate_replay(r.replay()), [])
        for name in SCENARIOS:
            r = drive(Match(name, provenance=True), bots("random"))
            self.assertEqual(v.validate_replay(r.replay()), [], name)
            if hasattr(v, "validate_cause"):
                for e in r.events:
                    self.assertEqual(v.validate_cause(e["cause"]), [], e)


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


if __name__ == "__main__":
    unittest.main()
