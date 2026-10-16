"""クラクラ型の本物の既定ボットの組み込みボット登録と、本物のエンジンの割り当てのテスト(17.5, 17.6)。

組み込みボット classic_* は game-clash/clash_bots の既定ボットを、選ばれたときだけ読み込んで作る。
エンジンの割り当ては runner/config.json と同じ形式の設定ファイル(一時フォルダに置く)で行う。
"""
import json
import subprocess
import sys
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import ROOT, RUNNER_DIR
from fakes import FakeContainerBackend

from arena_interface.replay import read_jsonl
from arena_interface.validate import validate_replay

from arena_runner.builtin_bots import BUILTIN, builtin_names, get_builtin
from arena_runner.games import ENGINE_NAMES, get_game
from arena_runner.sandbox.policy import BotFactory
from arena_runner.settings import RunLimits, SandboxSettings, Settings, load_settings
from arena_runner.store import Store
from arena_runner.tournament import plan_round_robin, run_match_spec
from arena_runner.types import BotRef

CLASSIC = {"classic_rush": "rush", "classic_turtle": "turtle", "classic_eco": "eco",
           "classic_balanced": "balanced", "classic_rule": "rule_sample"}
LEGACY = {"battlecats": {"idle": 1, "rush": 1, "eco": 1, "random": 1},
          "clash": {"idle": 1, "turtle": 1, "raider": 1}}


class Recording:
    def __init__(self, inner):
        self.inner = inner
        self.actions = []

    def decide(self, obs):
        a = self.inner.decide(obs)
        self.actions.append(a)
        return a


def real_settings(test):
    """{"engines": {"clash": "clash_engine"}} の設定ファイルを一時フォルダに書いて読む。"""
    path = helpers.temp_dir(test) / "config.json"
    path.write_text(json.dumps({"engines": {"clash": "clash_engine"}}), encoding="utf-8")
    return load_settings(path)


class RegistryTests(unittest.TestCase):
    def test_classic_bots_registered_with_version_1(self):
        names = builtin_names("clash")
        for name in CLASSIC:
            with self.subTest(name=name):
                self.assertIn(name, names)
                self.assertEqual(get_builtin("clash", name, version=1).version, 1)

    def test_classic_names_do_not_overlap_existing_and_existing_unchanged(self):
        for game, table in LEGACY.items():
            for name, version in table.items():
                with self.subTest(game=game, name=name):
                    self.assertEqual(get_builtin(game, name).version, version)
        self.assertEqual({n for n in BUILTIN["clash"] if not n.startswith("classic_")}, set(LEGACY["clash"]))
        self.assertEqual(set(BUILTIN["battlecats"]) & set(LEGACY["battlecats"]), set(LEGACY["battlecats"]))
        self.assertFalse(any(n.startswith("classic_") for n in BUILTIN["battlecats"]))

    def test_classic_bots_are_loaded_lazily(self):
        code = (
            "import sys; sys.path.insert(0, sys.argv[1])\n"
            "import arena_runner\n"
            "from arena_runner.builtin_bots import get_builtin, builtin_names\n"
            "assert 'classic_rush' in builtin_names('clash')\n"
            "assert get_builtin('clash', 'classic_rush').version == 1\n"
            "before = [m for m in ('clash_engine', 'clash_bots') if m in sys.modules]\n"
            "get_builtin('clash', 'classic_rush').factory(1, 0)\n"
            "after = [m for m in ('clash_engine', 'clash_bots') if m in sys.modules]\n"
            "print(before, after)\n")
        out = subprocess.run([sys.executable, "-c", code, str(RUNNER_DIR)], cwd=str(ROOT),
                             capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "[] ['clash_engine', 'clash_bots']")

    def test_factory_builds_the_matching_preset(self):
        import clash_bots
        import clash_engine
        for name, preset in CLASSIC.items():
            with self.subTest(name=name):
                bot = get_builtin("clash", name).factory(3, 0)
                ref = clash_bots.make_preset(preset, clash_engine.catalog("basic"))
                self.assertIs(type(bot), type(ref))
                self.assertTrue(callable(getattr(bot, "decide", None)))


class DeterminismTests(unittest.TestCase):
    def _actions(self, name, seed, seat):
        import clash_engine
        import dataclasses
        bot = Recording(get_builtin("clash", name).factory(seed, seat))
        other = get_builtin("clash", "classic_balanced").factory(seed, 1 - seat)
        bots = (bot, other) if seat == 0 else (other, bot)
        clash_engine.run_match(bots, dataclasses.replace(clash_engine.SCENARIOS["basic"], seed=seed, max_ticks=120))
        return bot.actions

    def test_same_seed_and_seat_same_actions(self):
        for name in CLASSIC:
            for seat in (0, 1):
                with self.subTest(name=name, seat=seat):
                    self.assertEqual(self._actions(name, 5, seat), self._actions(name, 5, seat))

    def test_new_instance_each_call(self):
        for name in CLASSIC:
            f = get_builtin("clash", name).factory
            self.assertIsNot(f(1, 0), f(1, 0))


class EngineAssignmentTests(unittest.TestCase):
    def test_default_stays_mock(self):
        self.assertEqual(Settings().engine_modules["clash"], "clash_mock")
        self.assertEqual(get_game("clash", Settings()).module_name, "clash_mock")

    def test_assignment_loads_real_engine_with_public_names(self):
        import clash_engine
        settings = real_settings(self)
        self.assertEqual(settings.engine_modules["clash"], "clash_engine")
        self.assertEqual(settings.engine_modules["battlecats"], "battlecats_mock")
        adapter = get_game("clash", settings)
        self.assertEqual(adapter.module_name, "clash_engine")
        for attr in ENGINE_NAMES:
            self.assertIn(attr, clash_engine.__all__)
        self.assertEqual(adapter.scenario_names(), sorted(clash_engine.SCENARIOS))

    def test_classic_builtins_play_on_real_engine_and_replay_is_valid(self):
        import clash_engine
        settings = real_settings(self)
        tmp = helpers.temp_dir(self)
        store = Store(tmp / "runner.sqlite3")
        self.addCleanup(store.close)
        backend = FakeContainerBackend()
        factory = BotFactory(store, backend, RunLimits(), SandboxSettings())

        def games(name):
            return get_game(name, settings)

        refs = [BotRef("builtin", "classic_rush", 1), BotRef("builtin", "classic_turtle", 1)]
        specs = plan_round_robin("clash", refs, ["basic"], [7], games=games)
        self.assertEqual(len(specs), 2)
        for spec in specs:
            with self.subTest(seats=[str(s) for s in spec.seats]):
                rec = run_match_spec(spec, factory, games, tmp / "replays")
                self.assertIsNone(rec.engine_error)
                lines = read_jsonl(rec.replay_path)
                self.assertEqual(validate_replay(lines), [])
                self.assertEqual(lines[0]["game"], "clash")
                adapter = games("clash")
                bots = tuple(get_builtin("clash", r.name).factory(spec.seed, i) for i, r in enumerate(spec.seats))
                expected = clash_engine.run_match(bots, adapter.scenario(spec.scenario, spec.seed)).summary
                self.assertEqual(rec.winner, expected["winner"])
                self.assertEqual(rec.ticks, expected["ticks"])
                self.assertEqual(rec.rules_fingerprint, adapter.rules_fingerprint("basic"))
                self.assertGreater(rec.seats[0].actions + rec.seats[1].actions, 0)
        self.assertEqual(backend.started_specs, [])


if __name__ == "__main__":
    unittest.main()
