"""ArenaSession(1試合の判断・適用・記録・介入の束ね)のテスト。

試合スレッドは使わず、テストが同期的に呼ぶ。エージェントの応答は受信箱(queue)からテストが
取り出して handle_reply に渡す(本番の試合スレッドの役)。時計は FakeClock。
"""
import queue
import unittest

import helpers
from helpers import WAIT, GatedAgent
from live_arena.clock import FakeClock
from live_arena.config import parse_match_config
from live_arena.decisions import ApprovalEvent, NoPendingApproval
from live_arena.games import get_live_game
from live_arena.logbook import LogBook
from live_arena.session import ArenaSession, MatchExport, NoReservation
from live_arena.texts import render_spectator_board

SPAWN = {"action": "spawn", "unit": "swordsman"}
ARCHER = {"action": "spawn", "unit": "archer"}
UPGRADE = {"action": "upgrade_income"}   # 開始資金 150 < 200 で無効


def make(test, game="battlecats", scenario="basic", operators=("agent", "agent"), mode="sync",
         approval=None, gated=True, max_ticks=None):
    doc = {"game": game, "scenario": scenario, "mode": mode, "max_ticks": max_ticks,
           "sides": [{"operator": operators[0]}, {"operator": operators[1]}]}
    if approval is not None:
        doc["approval"] = approval
    config = parse_match_config(doc)
    inbox = queue.Queue()
    log = LogBook()
    agents = [GatedAgent(), GatedAgent()] if gated else None
    s = ArenaSession(config, get_live_game(game), FakeClock(), log, inbox.put, agents=agents)
    test.addCleanup(s.close)
    return s, inbox, log, agents


def take_reply(s, inbox, now=0.0):
    reply = inbox.get(timeout=5)
    return s.handle_reply(reply, now)


def kinds(log, kind):
    return [e for e in log.entries() if e.kind == kind]


def interventions(log):
    return [e.data["type"] for e in kinds(log, "intervention")]


def run_idle(s, until):
    """両陣営が人間・リアルタイム(入力なしは待機)の試合を、until(log) が真になるか終わるまで進める。"""
    while not s.finished():
        if s.at_decision_point() and not s.decision_open():
            s.open_decision_point(0.0)
        if s.decision_open():
            assert s.try_resolve(0.0)
        if until():
            return True
        s.advance_tick()
        if until():
            return True
    return False


class OpenAndResolveTest(unittest.TestCase):
    def test_open_makes_both_observations_and_opens_decisions(self):
        s, inbox, log, agents = make(self)
        self.assertTrue(s.at_decision_point())
        self.assertFalse(s.decision_open())
        s.open_decision_point(0.0)
        self.assertTrue(s.decision_open())
        for p in (0, 1):
            self.assertTrue(agents[p].wait_called(1))
            self.assertEqual(agents[p].calls[0]["player"], p)
            self.assertEqual(agents[p].calls[0]["tick"], 0)
        self.assertFalse(s.try_resolve(0.0))   # 同期: 応答まで未確定
        self.assertEqual([e.data["type"] for e in kinds(log, "agent")], ["request", "request"])

    def test_apply_in_side_order_and_fill_record_and_attach_events(self):
        s, inbox, log, agents = make(self)
        s.open_decision_point(0.0)
        agents[1].release(UPGRADE)     # 後手が先に応答しても適用は陣営0,1 の順
        take_reply(s, inbox)
        self.assertFalse(s.try_resolve(0.0))
        agents[0].release(SPAWN)
        take_reply(s, inbox)
        self.assertTrue(s.try_resolve(0.0))
        self.assertFalse(s.decision_open())
        entries = [e for e in log.entries() if e.kind in ("decision", "event")]
        self.assertEqual([(e.kind, e.decision_id) for e in entries],
                         [("decision", "t0p0"), ("event", "t0p0"), ("decision", "t0p1"), ("event", "t0p1")])
        d0, d1 = entries[0].data, entries[2].data
        self.assertEqual((d0["valid"], d0["reason"], d0["action_seq"], d0["decided_by"]), (True, "ok", 0, "agent"))
        self.assertEqual((d1["valid"], d1["action_seq"]), (False, 1))
        self.assertIsNotNone(d1["reason"])
        self.assertIn("できませんでした", entries[2].text)   # play-console と同じ無効の説明
        self.assertEqual(entries[1].data["event"]["event"], "spawn")
        self.assertEqual(entries[1].data["event"]["cause"]["action_seq"], 0)
        self.assertEqual(entries[3].data["event"]["event"], "invalid_action")
        self.assertIn("由来: t0p0", entries[1].text)

    def test_agent_error_is_recorded_as_bot_error_before_wait(self):
        s, inbox, log, agents = make(self)
        s.open_decision_point(0.0)
        agents[0].release(error=RuntimeError("boom"))
        agents[1].release(WAIT)
        take_reply(s, inbox)
        take_reply(s, inbox)
        self.assertTrue(s.try_resolve(0.0))
        dec = kinds(log, "decision")[0]
        self.assertEqual(dec.data["decided_by"], "error_wait")
        self.assertEqual(dec.data["action"], WAIT)
        bot_errors = [e for e in kinds(log, "event") if e.data["event"]["event"] == "bot_error"]
        self.assertEqual(len(bot_errors), 1)
        self.assertEqual(bot_errors[0].data["event"]["error"], "RuntimeError: boom")
        self.assertEqual(bot_errors[0].decision_id, "t0p0")

    def test_events_on_later_ticks_attach_to_original_decision(self):
        s, inbox, log, _ = make(self, operators=("human", "human"), mode="realtime", gated=False)
        s.reserve(0, SPAWN)

        def base_hit():
            return any(e.data["event"]["event"] == "base_hit" for e in kinds(log, "event"))
        self.assertTrue(run_idle(s, base_hit))
        hit = next(e for e in kinds(log, "event") if e.data["event"]["event"] == "base_hit")
        self.assertGreater(hit.tick, 0)
        self.assertEqual(hit.decision_id, "t0p0")
        self.assertIn("unit_id", hit.data["event"]["cause"])
        self.assertIn("ユニット ID", hit.text)
        dec = kinds(log, "decision")[0]
        self.assertEqual((dec.decision_id, dec.data["decided_by"], dec.data["human_involved"]), ("t0p0", "human", True))
        self.assertTrue(dec.data["reserved"])

    def test_events_logged_as_they_happen(self):
        s, inbox, log, _ = make(self, operators=("human", "human"), mode="realtime", gated=False)
        seen = []
        log.subscribe(lambda e: seen.append((e.kind, s.tick)))
        s.reserve(0, SPAWN)
        s.open_decision_point(0.0)
        s.try_resolve(0.0)
        self.assertIn(("event", 0), seen)
        n = len(seen)
        for _ in range(60):
            s.advance_tick()
        self.assertGreater(len(seen), n)


class InterventionTest(unittest.TestCase):
    def test_operator_mode_reservation_and_cancel_are_logged(self):
        s, inbox, log, _ = make(self)
        s.set_operator(1, "human")
        s.set_mode("realtime")
        s.reserve(0, SPAWN)
        s.cancel_reservation(0)
        self.assertEqual(interventions(log), ["operator", "mode", "reserve", "cancel_reservation"])
        self.assertEqual(kinds(log, "intervention")[0].data["operator"], "human")
        with self.assertRaises(NoReservation):
            s.cancel_reservation(0)
        with self.assertRaises(ValueError):
            s.reserve(0, {"action": "fly"})
        with self.assertRaises(ValueError):
            s.set_operator(0, "robot")
        with self.assertRaises(ValueError):
            s.set_mode("turbo")
        self.assertEqual(len(kinds(log, "intervention")), 4)

    def test_reservation_resolves_waiting_human(self):
        s, inbox, log, agents = make(self, operators=("human", "agent"))
        s.open_decision_point(0.0)
        self.assertEqual(s.snapshot()["waiting_for"][0], {"player": 0, "what": "human"})
        s.reserve(0, SPAWN)
        agents[1].release(WAIT)
        take_reply(s, inbox)
        self.assertTrue(s.try_resolve(0.0))
        dec = kinds(log, "decision")[0]
        self.assertEqual((dec.data["decided_by"], dec.data["action"]), ("human", SPAWN))
        self.assertIsNone(s.snapshot()["reservations"][0])

    def test_approval_is_logged_and_decides(self):
        s, inbox, log, agents = make(self, operators=("agent_approval", "agent"))
        with self.assertRaises(NoPendingApproval):
            s.approve(0, "approve", None, 0.0)
        s.open_decision_point(0.0)
        agents[0].release(SPAWN)
        agents[1].release(WAIT)
        events = [take_reply(s, inbox), take_reply(s, inbox)]
        self.assertIn(ApprovalEvent(player=0, decision_id="t0p0"), events)
        snap = s.snapshot()
        self.assertEqual(snap["approvals"][0]["decision_id"], "t0p0")
        self.assertEqual(snap["approvals"][0]["proposal"], SPAWN)
        self.assertIn("剣士", snap["approvals"][0]["proposal_text"])
        self.assertIn({"player": 0, "what": "approval"}, snap["waiting_for"])
        self.assertFalse(s.try_resolve(0.0))
        s.approve(0, "replace", ARCHER, 0.0)
        self.assertTrue(s.try_resolve(0.0))
        self.assertEqual(interventions(log), ["approval"])
        self.assertEqual(kinds(log, "intervention")[0].data["choice"], "replace")
        dec = kinds(log, "decision")[0]
        self.assertEqual((dec.data["decided_by"], dec.data["proposal"], dec.data["action"]),
                         ("replaced", SPAWN, ARCHER))

    def test_note_is_logged_and_delivered_with_next_observation(self):
        s, inbox, log, agents = make(self)
        note_id = s.add_note(0, "守りを固めて")
        self.assertEqual(note_id, 1)
        note = kinds(log, "intervention")[0]
        self.assertEqual((note.data["type"], note.data["note_id"], note.data["text"], note.player, note.tick),
                         ("note", 1, "守りを固めて", 0, 0))
        s.open_decision_point(0.0)
        self.assertTrue(agents[0].wait_called(1))
        self.assertEqual(agents[0].calls[0]["operator_notes"], [{"tick": 0, "text": "守りを固めて"}])
        agents[1].wait_called(1)
        self.assertNotIn("operator_notes", agents[1].calls[0])
        agents[0].release(WAIT)
        agents[1].release(WAIT)
        take_reply(s, inbox)
        take_reply(s, inbox)
        s.try_resolve(0.0)
        self.assertEqual(kinds(log, "decision")[0].data["notes_delivered"], [1])
        for bad in ("", "あ" * 1001):
            with self.assertRaises(ValueError):
                s.add_note(0, bad)


class FinishTest(unittest.TestCase):
    def test_end_and_finish_log_result_once(self):
        s, inbox, log, _ = make(self, operators=("human", "human"), mode="realtime", gated=False)
        run_idle(s, lambda: s.tick >= 7)
        s.end()
        self.assertTrue(s.finished())
        result = s.finish()
        self.assertIs(s.finish(), result)
        self.assertIn("end", interventions(log))
        ends = [e for e in kinds(log, "event") if e.data["event"]["event"] == "match_end"]
        self.assertEqual(len(ends), 1)
        self.assertIsNone(ends[0].decision_id)
        self.assertIn("行動に由来しない", ends[0].text)
        systems = [e for e in kinds(log, "system") if e.data["type"] == "match_end"]
        self.assertEqual(len(systems), 1)
        self.assertTrue(systems[0].data["aborted"])
        self.assertIn("打ち切り", systems[0].text)
        export = s.export()
        self.assertIsInstance(export, MatchExport)
        self.assertTrue(export.aborted)
        self.assertEqual(export.entries, log.entries())

    def test_natural_end(self):
        s, inbox, log, _ = make(self, scenario="short", operators=("human", "human"), mode="realtime",
                                gated=False)
        self.assertFalse(run_idle(s, lambda: False))
        result = s.finish()
        self.assertEqual(result.summary["ticks"], 20)
        system = [e for e in kinds(log, "system") if e.data["type"] == "match_end"][0]
        self.assertFalse(system.data["aborted"])
        self.assertEqual(system.data["summary"], result.summary)
        self.assertEqual(kinds(log, "system")[0].data["type"], "match_start")
        self.assertIsNotNone(s.snapshot()["result"])


class SnapshotTest(unittest.TestCase):
    def test_snapshot_has_board_status_reservations(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                s, inbox, log, _ = make(self, game=game, gated=False)
                s.reserve(1, WAIT)
                snap = s.snapshot()
                obs0 = snap["observations"][0]
                self.assertEqual(snap["board"], render_spectator_board(game, obs0, snap["catalog"]))
                self.assertEqual((snap["game"], snap["tick"], snap["mode"]), (game, 0, "sync"))
                self.assertEqual(snap["operators"], ["agent", "agent"])
                self.assertEqual(snap["reservations"], [None, WAIT])
                self.assertEqual(snap["approvals"], [None, None])
                self.assertEqual(snap["waiting_for"], [])
                self.assertTrue(snap["status_lines"][0].startswith("tick 0"))
                self.assertIn("先手", snap["legend"])
                self.assertIsNone(snap["result"])
                self.assertEqual(snap["last_seq"], log.last_seq())


if __name__ == "__main__":
    unittest.main()
