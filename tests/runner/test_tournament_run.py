"""試合の実行と記録のテスト(2.6, 2.7, 5.7, 6.4, 11.2, 11.3)。

両エンジンのモック、組み込みボット、偽のコンテナ部品を使う。
"""
import json
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import FakeContainerBackend, reply

import battlecats_mock
import clash_mock
from arena_interface.replay import read_jsonl
from arena_interface.validate import validate_replay

from arena_runner.builtin_bots import get_builtin
from arena_runner.games import get_game
from arena_runner.sandbox.policy import BotFactory
from arena_runner.settings import RunLimits, SandboxSettings, Settings
from arena_runner.store import Store
from arena_runner.tournament import plan_gauntlet, plan_round_robin, run_match_spec
from arena_runner.types import BotRef, MatchRecord

SOURCE = "def decide(obs):\n    return {'action': 'wait'}\n"


def games(name):
    return get_game(name, Settings())


class BrokenReplay:
    """リプレイの検証に失敗する結果を返すゲームの窓口(本物の窓口を包む)。"""

    def __init__(self, inner, mode):
        self.inner = inner
        self.mode = mode

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def run(self, bots, scenario):
        if self.mode == "raise":
            for b in bots:   # 試合の途中まで進んだことにする
                b.decide({"money": 0, "tick": 0})
            raise RuntimeError("エンジンが落ちました")
        result = self.inner.run(bots, scenario)
        lines = result.replay()

        class Result:
            summary = result.summary

            def replay(self_inner):
                return lines[:-1]   # summary の行が無い
        return Result()


class RunBase(unittest.TestCase):
    def setUp(self):
        self.tmp = helpers.temp_dir(self)
        self.store = Store(self.tmp / "runner.sqlite3")
        self.addCleanup(self.store.close)
        self.script, _ = self.store.register_version("mine", SOURCE, None, "")
        self.backend = FakeContainerBackend()
        self.factory = BotFactory(self.store, self.backend, RunLimits(), SandboxSettings())


class RecordTest(RunBase):
    def test_builtin_match_record_matches_engine(self):
        for game, a, b in (("battlecats", "rush", "eco"), ("clash", "turtle", "raider")):
            with self.subTest(game=game):
                spec = plan_round_robin(game, [BotRef("builtin", a, 1), BotRef("builtin", b, 1)], ["basic"], [5],
                                        games=games)[1]
                rec = run_match_spec(spec, self.factory, games, self.tmp / "replays" / game)
                self.assertIsInstance(rec, MatchRecord)
                self.assertIs(rec.spec, spec)
                self.assertIsNone(rec.engine_error)
                adapter = games(game)
                engine = battlecats_mock if game == "battlecats" else clash_mock
                bots = tuple(get_builtin(game, r.name).factory(spec.seed, i) for i, r in enumerate(spec.seats))
                expected = engine.run_match(bots, adapter.scenario(spec.scenario, spec.seed)).summary
                self.assertEqual(rec.winner, expected["winner"])
                self.assertEqual(rec.ticks, expected["ticks"])
                self.assertEqual(rec.seats[0].actions + rec.seats[1].actions, expected["action_count"])
                self.assertEqual(rec.seats[0].invalid + rec.seats[1].invalid, expected["invalid_actions"])
                self.assertEqual(rec.seats[0].damage_dealt, expected["damage_dealt"][0])
                self.assertEqual(rec.seats[0].damage_taken, expected["damage_dealt"][1])
                self.assertEqual(rec.seats[1].damage_taken, expected["damage_dealt"][0])
                self.assertEqual(rec.rules_fingerprint, adapter.rules_fingerprint("basic"))
                self.assertEqual(self.backend.started_specs, [])

    def test_dev_replay_saved_in_contract_format(self):
        spec = plan_gauntlet("battlecats", BotRef("builtin", "rush", 1), [BotRef("builtin", "idle", 1)],
                             ["short"], [3], "dev", games=games)[0]
        rec = run_match_spec(spec, self.factory, games, self.tmp / "replays")
        self.assertIsNotNone(rec.replay_path)
        lines = read_jsonl(rec.replay_path)
        self.assertEqual(validate_replay(lines), [])
        self.assertEqual(lines[0]["seed"], 3)
        self.assertEqual(lines[-1]["winner"], rec.winner)

    def test_holdout_keeps_no_replay_or_events(self):
        spec = plan_gauntlet("clash", BotRef("builtin", "raider", 1), [BotRef("builtin", "idle", 1)],
                             ["short"], [9001], "holdout", games=games)[0]
        replays = self.tmp / "replays"
        rec = run_match_spec(spec, self.factory, games, replays)
        self.assertIsNone(rec.replay_path)
        self.assertFalse(replays.exists() and any(replays.rglob("*")))
        self.assertNotIn("events", json.dumps(rec.__dict__, default=lambda o: getattr(o, "__dict__", str(o))))

    def test_no_replay_dir_means_no_file(self):
        spec = plan_round_robin("battlecats", [BotRef("builtin", "rush", 1), BotRef("builtin", "idle", 1)],
                                ["short"], [1], games=games)[0]
        self.assertIsNone(run_match_spec(spec, self.factory, games, None).replay_path)


class ContainerTest(RunBase):
    def test_script_seat_uses_new_container_per_match_and_closes(self):
        plan = plan_gauntlet("battlecats", self.script, [BotRef("builtin", "rush", 1)], ["short"], [1], "dev",
                             games=games)
        recs = [run_match_spec(s, self.factory, games, None) for s in plan]
        self.assertEqual(len(self.backend.sessions), 2)
        self.assertEqual([s.close_count for s in self.backend.sessions], [1, 1])
        for spec, rec in zip(plan, recs):
            seat = spec.seats.index(self.script)
            self.assertGreater(rec.seats[seat].actions, 0)
            self.assertEqual(rec.seats[seat].anomalies, 0)

    def test_script_vs_script_two_containers(self):
        other, _ = self.store.register_version("other", SOURCE + "# v\n", None, "")
        spec = plan_round_robin("clash", [self.script, other], ["short"], [1], games=games)[0]
        run_match_spec(spec, self.factory, games, None)
        self.assertEqual(len(self.backend.sessions), 2)
        self.assertNotEqual(self.backend.started_specs[0].name, self.backend.started_specs[1].name)
        self.assertTrue(all(s.close_count == 1 for s in self.backend.sessions))

    def test_anomalies_are_counted(self):
        def responder(msg):
            if msg.get("type") == "load":
                return [reply({"type": "ready"})]
            return [reply({"type": "error", "seq": msg["seq"], "error": "boom"})]
        backend = FakeContainerBackend(responder=responder)
        factory = BotFactory(self.store, backend, RunLimits(), SandboxSettings())
        spec = plan_gauntlet("battlecats", self.script, [BotRef("builtin", "idle", 1)], ["short"], [1], "dev",
                             games=games)[0]
        rec = run_match_spec(spec, factory, games, None)
        self.assertGreater(rec.seats[0].anomaly_kinds.get("error", 0), 0)
        self.assertEqual(backend.sessions[0].close_count, 1)

    def test_engine_exception_still_closes_containers(self):
        spec = plan_gauntlet("battlecats", self.script, [BotRef("builtin", "idle", 1)], ["short"], [1], "dev",
                             games=games)[0]
        rec = run_match_spec(spec, self.factory, lambda g: BrokenReplay(games(g), "raise"), self.tmp / "r")
        self.assertIn("エンジンが落ちました", rec.engine_error)
        self.assertIsNone(rec.replay_path)
        self.assertEqual(self.backend.sessions[0].close_count, 1)

    def test_second_seat_creation_failure_closes_first(self):
        missing = BotRef("script", "mine", 9)
        spec = plan_gauntlet("battlecats", self.script, [missing], ["short"], [1], "dev", games=games)[0]
        with self.assertRaises(Exception):
            run_match_spec(spec, self.factory, games, None)
        self.assertEqual([s.close_count for s in self.backend.sessions], [1])


class EngineErrorTest(RunBase):
    def test_replay_validation_failure_is_engine_error(self):
        spec = plan_gauntlet("clash", BotRef("builtin", "raider", 1), [BotRef("builtin", "idle", 1)],
                             ["short"], [4], "dev", games=games)[0]
        rec = run_match_spec(spec, self.factory, lambda g: BrokenReplay(games(g), "bad"), self.tmp / "r")
        self.assertIsNotNone(rec.engine_error)
        self.assertIn("summary", rec.engine_error)
        self.assertIsNone(rec.replay_path)
        self.assertEqual(rec.spec.seed, 4)


if __name__ == "__main__":
    unittest.main()
