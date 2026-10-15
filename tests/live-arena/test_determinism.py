"""決定性と指示メモの統合テスト(3.1, 3.6, 3.7, 6.3, 6.4, 12.2)。

- 同期・両陣営エージェント(ダミー方針)・メモなしの ArenaSession の結果が、由来を除いて
  既存の対戦関数 run_match の結果と一致する(両ゲーム・複数シナリオ)。
- ログの判断の記録から取り出した「実行された行動の列」だけで再実行すると同じ結果になる。
- 指示メモつきの観測が契約の検証を通り、ダミー方針の結果がメモの有無で変わらない。
"""
import queue
import unittest

import helpers
from helpers import drive_session, strip_cause
from agent_mock import AgentMock
from arena_interface.validate import validate_observation
from live_arena.clock import FakeClock
from live_arena.config import parse_match_config
from live_arena.games import get_live_game
from live_arena.logbook import LogBook
from live_arena.session import ArenaSession

CASES = [
    ("battlecats", "basic", ("threshold", "random")),
    ("battlecats", "decisive", ("threshold", "spawn")),
    ("battlecats", "short", ("random", "threshold")),
    ("clash", "basic", ("script", "random")),
    ("clash", "wide", ("random", "script")),
    ("clash", "short", ("script", "script")),
]


def config(game, scenario, policies, mode="sync", seed=None):
    return parse_match_config({
        "game": game, "scenario": scenario, "mode": mode, "seed": seed, "speed": "max",
        "sides": [{"agent": {"kind": "policy", "name": n}} for n in policies]})


def run_session(test, cfg, agents=None, notes=None):
    inbox = queue.Queue()
    log = LogBook()
    s = ArenaSession(cfg, get_live_game(cfg.game), FakeClock(), log, inbox.put, agents=agents)
    test.addCleanup(s.close)
    if notes:
        # 判断点を開く直前にメモを足しながら回す
        orig = s.open_decision_point

        def open_with_note(now):
            for p in (0, 1):
                s.add_note(p, f"tick {s.tick} の指示: 前に出て")
            return orig(now)
        s.open_decision_point = open_with_note
    return drive_session(s, inbox), log


def same(test, a, b):
    test.assertEqual(strip_cause(a.events), strip_cause(b.events))
    test.assertEqual(a.states, b.states)
    test.assertEqual(a.summary, b.summary)
    test.assertEqual(a.actions, b.actions)


class Recorder:
    """方針の前で観測を記録するエージェント。"""

    def __init__(self, agent):
        self.agent, self.seen = agent, []

    def decide(self, obs):
        self.seen.append(obs)
        return self.agent.decide(obs)


class Script:
    """決まった行動の列を順に返すボット。"""

    def __init__(self, actions):
        self.actions = list(actions)

    def decide(self, obs):
        return self.actions.pop(0)


class SameAsRunMatchTest(unittest.TestCase):
    def test_sync_agents_equal_run_match(self):
        for game, scenario, policies in CASES:
            with self.subTest(game=game, scenario=scenario):
                cfg = config(game, scenario, policies)
                spec = get_live_game(game).spec
                sc = spec.make_scenario(scenario)
                expected = spec.run_match([AgentMock(spec.make_policy(policies[p], sc, p)) for p in (0, 1)], sc)
                result, log = run_session(self, cfg)
                same(self, result, expected)
                self.assertTrue(all("cause" in ev for ev in result.events))
                self.assertGreater(result.summary["action_count"], 0)

    def test_interval_comes_from_scenario(self):
        cfg = config("battlecats", "short", ("threshold", "threshold"))
        result, log = run_session(self, cfg)
        ticks = sorted({e.data["exec_tick"] for e in log.entries() if e.kind == "decision"})
        sc = get_live_game("battlecats").spec.make_scenario("short")
        self.assertEqual(ticks, list(range(0, sc.max_ticks, sc.interval)))


class ReplayFromActionsTest(unittest.TestCase):
    def test_executed_actions_reproduce_result(self):
        for game, scenario, policies in CASES[:2] + CASES[3:5]:
            for mode in ("sync", "realtime"):
                with self.subTest(game=game, scenario=scenario, mode=mode):
                    cfg = config(game, scenario, policies, mode=mode)
                    result, log = run_session(self, cfg)
                    executed = [[], []]
                    for e in log.entries():
                        if e.kind == "decision":
                            executed[e.player].append(e.data["action"])
                    spec = get_live_game(game).spec
                    again = spec.run_match([Script(executed[0]), Script(executed[1])], spec.make_scenario(scenario))
                    same(self, result, again)


class OperatorNotesTest(unittest.TestCase):
    def test_noted_observations_are_valid_and_do_not_change_result(self):
        for game, scenario, policies in (CASES[0], CASES[3]):
            with self.subTest(game=game):
                cfg = config(game, scenario, policies)
                spec = get_live_game(game).spec
                sc = spec.make_scenario(scenario)
                agents = [Recorder(AgentMock(spec.make_policy(policies[p], sc, p))) for p in (0, 1)]
                with_notes, log = run_session(self, cfg, agents=agents, notes=True)
                without, _ = run_session(self, cfg)
                same(self, with_notes, without)
                for p in (0, 1):
                    noted = [o for o in agents[p].seen if "operator_notes" in o]
                    self.assertEqual(len(noted), len(agents[p].seen))
                    self.assertGreater(len(noted), 0)
                    for o in noted:
                        self.assertEqual(validate_observation(o, game), [])
                        self.assertEqual(o["operator_notes"][-1]["tick"], o["tick"])
                delivered = [e.data["notes_delivered"] for e in log.entries() if e.kind == "decision"]
                self.assertTrue(all(len(d) == 1 for d in delivered))


if __name__ == "__main__":
    unittest.main()
