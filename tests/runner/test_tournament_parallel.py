"""並行実行と実行時間の上限のテスト(5.6, 7.3, 11.1)。テスト用の時計を使う。"""
import dataclasses
import threading
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import FakeClock, FakeContainerBackend

from arena_runner.games import get_game
from arena_runner.metrics import summarize
from arena_runner.sandbox.policy import BotFactory
from arena_runner.settings import RunLimits, SandboxSettings, Settings
from arena_runner.store import Store
from arena_runner.tournament import plan_gauntlet, plan_round_robin, run_plan
from arena_runner.types import BotRef, TournamentResult

SOURCE = "def decide(obs):\n    return {'action': 'wait'}\n"
RUSH = BotRef("builtin", "rush", 1)
ECO = BotRef("builtin", "eco", 1)
RANDOM = BotRef("builtin", "random", 1)
IDLE = BotRef("builtin", "idle", 1)


def games(name):
    return get_game(name, Settings())


class TickingGames:
    """試合を1つ行うたびにテスト用の時計を進めるゲームの窓口。"""

    def __init__(self, clock, seconds):
        self.clock = clock
        self.seconds = seconds
        self.started = 0
        self.lock = threading.Lock()

    def __call__(self, name):
        outer = self
        inner = games(name)

        class Adapter:
            def __getattr__(self, attr):
                return getattr(inner, attr)

            def run(self, bots, scenario):
                with outer.lock:
                    outer.started += 1
                    outer.clock.advance(outer.seconds)
                return inner.run(bots, scenario)
        return Adapter()


def strip(records):
    return [dataclasses.replace(r, replay_path=None) for r in records]


class ParallelBase(unittest.TestCase):
    def setUp(self):
        self.tmp = helpers.temp_dir(self)
        self.store = Store(self.tmp / "runner.sqlite3")
        self.addCleanup(self.store.close)
        self.script, _ = self.store.register_version("mine", SOURCE, None, "")

    def factory(self, limits, backend=None):
        return BotFactory(self.store, backend or FakeContainerBackend(), limits, SandboxSettings())


class ParallelTest(ParallelBase):
    def test_parallel_1_and_4_give_same_records_and_metrics(self):
        plan = plan_round_robin("battlecats", [RUSH, ECO, RANDOM], ["short", "basic"], [1, 2], games=games)
        results = {}
        for p in (1, 4):
            limits = RunLimits(parallelism=p)
            results[p] = run_plan(plan, self.factory(limits), games, limits, self.tmp / f"rep{p}")
            self.assertIsInstance(results[p], TournamentResult)
            self.assertFalse(results[p].truncated)
            self.assertEqual([r.spec.index for r in results[p].records], list(range(len(plan))))
        self.assertEqual(strip(results[1].records), strip(results[4].records))
        for bot in (RUSH, ECO, RANDOM):
            for by in ("all", "opponent", "seat"):
                self.assertEqual(summarize(results[1].records, bot, by), summarize(results[4].records, bot, by))
        self.assertTrue(all(r.replay_path for r in results[4].records))

    def test_parallel_with_script_bots_reads_sources_safely(self):
        plan = plan_gauntlet("clash", self.script, [IDLE, BotRef("builtin", "raider", 1)], ["short"], [1, 2], "dev",
                             games=games)
        backend = FakeContainerBackend()
        limits = RunLimits(parallelism=4)
        res = run_plan(plan, self.factory(limits, backend), games, limits, None)
        self.assertEqual(len(res.records), len(plan))
        self.assertTrue(all(r.engine_error is None for r in res.records))
        self.assertEqual(len(backend.sessions), len(plan))
        self.assertTrue(all(s.close_count == 1 for s in backend.sessions))

    def test_same_plan_twice_is_deterministic(self):
        plan = plan_gauntlet("battlecats", RANDOM, [RUSH, ECO], ["basic"], [11, 12], "dev", games=games)
        limits = RunLimits(parallelism=2)
        a = run_plan(plan, self.factory(limits), games, limits, None)
        b = run_plan(plan, self.factory(limits), games, limits, None)
        self.assertEqual(a.records, b.records)
        self.assertEqual(summarize(a.records, RANDOM), summarize(b.records, RANDOM))


class WallClockTest(ParallelBase):
    def test_truncates_after_wall_limit_with_completed_matches_only(self):
        plan = plan_round_robin("battlecats", [RUSH, IDLE], ["short"], [1, 2, 3, 4], games=games)   # 8試合
        clock = FakeClock()
        ticking = TickingGames(clock, 4.0)
        limits = RunLimits(parallelism=1, max_wall_seconds=10)
        res = run_plan(plan, self.factory(limits), ticking, limits, None, clock=clock)
        self.assertTrue(res.truncated)
        self.assertEqual(ticking.started, 3)          # 0秒・4秒・8秒に始め、12秒で打ち切り
        self.assertEqual([r.spec.index for r in res.records], [0, 1, 2])
        self.assertEqual(res.elapsed_s, 12.0)

    def test_parallel_does_not_exceed_in_flight_and_truncates(self):
        plan = plan_round_robin("battlecats", [RUSH, IDLE], ["short"], [1, 2, 3, 4, 5], games=games)  # 10試合
        clock = FakeClock()
        ticking = TickingGames(clock, 3.0)
        limits = RunLimits(parallelism=2, max_wall_seconds=10)
        res = run_plan(plan, self.factory(limits), ticking, limits, None, clock=clock)
        self.assertTrue(res.truncated)
        self.assertLess(len(res.records), len(plan))
        self.assertEqual(len(res.records), ticking.started)
        self.assertEqual([r.spec.index for r in res.records], list(range(len(res.records))))

    def test_not_truncated_when_within_limit(self):
        plan = plan_round_robin("battlecats", [RUSH, IDLE], ["short"], [1], games=games)
        clock = FakeClock()
        limits = RunLimits(max_wall_seconds=100)
        res = run_plan(plan, self.factory(limits), TickingGames(clock, 1.0), limits, None, clock=clock)
        self.assertFalse(res.truncated)
        self.assertEqual(len(res.records), 2)
        self.assertEqual(res.elapsed_s, 2.0)


if __name__ == "__main__":
    unittest.main()
