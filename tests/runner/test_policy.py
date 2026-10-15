"""BotFactory(ボットの種類ごとの実行方針の強制)のテスト(1.2〜1.6, 2.6, 4.4)。

偽のコンテナ部品と一時保存先を使う。Docker は使わない。
"""
import dataclasses
import inspect
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import AVAILABLE_STATUS, FakeContainerBackend

from arena_runner.builtin_bots import RushBot
from arena_runner.errors import ConfigError, SandboxUnavailableError
from arena_runner.sandbox.policy import BotFactory
from arena_runner.sandbox.protocol import DockerState, DockerStatus
from arena_runner.sandbox.sandboxed_bot import SandboxDecisionError, SandboxedBot
from arena_runner.settings import RunLimits, SandboxSettings
from arena_runner.store import Store
from arena_runner.types import BotRef

SOURCE = "def decide(obs):\n    return {'action': 'wait'}\n"

UNAVAILABLE = [
    DockerStatus(DockerState.NOT_INSTALLED, None, "Docker が見つかりません。", "Docker Desktop を導入してください。"),
    DockerStatus(DockerState.DAEMON_DOWN, None, "Docker は導入済みですが動いていません。", "Docker Desktop を起動してください。"),
    DockerStatus(DockerState.IMAGE_MISSING, "24.0.7", "実行用イメージ python:3.12-slim がありません。",
                 "`docker pull python:3.12-slim` を実行してください。"),
]


class PolicyTestBase(unittest.TestCase):
    def setUp(self):
        self.store = Store(helpers.temp_dir(self) / "runner.sqlite3")
        self.addCleanup(self.store.close)
        self.script, _ = self.store.register_version("my_bot", SOURCE, None, "")

    def factory(self, backend, limits=RunLimits(), settings=SandboxSettings()):
        return BotFactory(self.store, backend, limits, settings)


class BuiltinTest(PolicyTestBase):
    def test_builtin_runs_in_process_without_docker(self):
        backend = FakeContainerBackend(status=UNAVAILABLE[0])
        f = self.factory(backend)
        f.preflight([BotRef("builtin", "rush", 1), BotRef("builtin", "idle", 1)], "battlecats")
        bot = f.create(BotRef("builtin", "rush", 1), "battlecats", seed=5, seat=0)
        self.assertIsInstance(bot.inner, RushBot)
        self.assertIsInstance(bot.decide({"money": 0}), dict)
        bot.close()
        bot.close()
        self.assertEqual(backend.check_calls, 0)
        self.assertEqual(backend.started_specs, [])

    def test_builtin_only_passes_in_every_docker_state(self):
        for status in UNAVAILABLE + [AVAILABLE_STATUS]:
            with self.subTest(state=status.state):
                backend = FakeContainerBackend(status=status)
                self.factory(backend).preflight([BotRef("builtin", "turtle", 1)], "clash")
                self.assertEqual(backend.check_calls, 0)

    def test_builtin_forwards_hooks(self):
        f = self.factory(FakeContainerBackend())

        class HookBot:
            def __init__(self):
                self.got = []

            def decide(self, obs):
                return {"action": "wait"}

            def on_events(self, events):
                self.got.append(events)

        from arena_runner import builtin_bots
        name = "hook_policy_test"
        if name not in builtin_bots.BUILTIN["battlecats"]:
            builtin_bots.register_builtin("battlecats", name, 1, lambda seed, seat: HookBot())
        bot = f.create(BotRef("builtin", name, 1), "battlecats", seed=1, seat=1)
        bot.on_events([1])
        self.assertEqual(bot.inner.got, [[1]])
        self.assertIsNone(getattr(bot, "on_action_result", None))


class ScriptTest(PolicyTestBase):
    def test_script_starts_new_container_with_stored_source_each_call(self):
        backend = FakeContainerBackend()
        f = self.factory(backend)
        f.preflight([self.script, BotRef("builtin", "rush", 1)], "battlecats")
        self.assertEqual(backend.check_calls, 1)
        a = f.create(self.script, "battlecats", seed=1, seat=0)
        b = f.create(self.script, "battlecats", seed=1, seat=1)
        self.assertIsInstance(a, SandboxedBot)
        self.assertEqual(len(backend.started_specs), 2)
        self.assertNotEqual(backend.started_specs[0].name, backend.started_specs[1].name)
        self.assertEqual(backend.started_specs[0].label, backend.started_specs[1].label)
        load = backend.sessions[0].sent[0]
        self.assertIn('"type": "load"', load)
        self.assertIn("def decide(obs)", load)
        self.assertEqual(a.decide({"tick": 0}), {"action": "wait"})
        a.close()
        b.close()
        self.assertEqual([s.close_count for s in backend.sessions], [1, 1])

    def test_script_uses_given_sandbox_settings(self):
        backend = FakeContainerBackend()
        settings = SandboxSettings(memory="128m")
        self.factory(backend, settings=settings).create(self.script, "clash", seed=1, seat=0)
        self.assertEqual(backend.started_specs[0].settings, settings)

    def test_preflight_rejects_script_when_docker_unavailable(self):
        for status in UNAVAILABLE:
            with self.subTest(state=status.state):
                backend = FakeContainerBackend(status=status)
                with self.assertRaises(SandboxUnavailableError) as cm:
                    self.factory(backend).preflight([BotRef("builtin", "rush", 1), self.script], "battlecats")
                e = cm.exception
                self.assertIs(e.status, status)
                text = str(e)
                self.assertIn("Docker", text)
                self.assertIn(status.message_ja, text)
                self.assertIn(status.hint_ja, text)
                self.assertIn(str(self.script), text)
                self.assertEqual(backend.started_specs, [])

    def test_container_start_failure_becomes_startup_failed_bot(self):
        backend = FakeContainerBackend(start_error=OSError("docker が起動できません"))
        bot = self.factory(backend).create(self.script, "battlecats", seed=1, seat=0)
        with self.assertRaises(SandboxDecisionError) as cm:
            bot.decide({})
        self.assertEqual(cm.exception.kind, "startup_failed")
        bot.close()

    def test_no_in_process_path_for_scripts_in_any_setting(self):
        settings_variants = [SandboxSettings(), SandboxSettings(image="other:1", memory="64m"),
                             dataclasses.replace(SandboxSettings(), user="1000:1000")]
        limits_variants = [RunLimits(), RunLimits(parallelism=4, decision_timeout_s=10.0)]
        for s in settings_variants:
            for lim in limits_variants:
                backend = FakeContainerBackend()
                bot = self.factory(backend, lim, s).create(self.script, "battlecats", seed=3, seat=1)
                self.assertIsInstance(bot, SandboxedBot)
                self.assertEqual(len(backend.started_specs), 1)
                bot.close()
        # 実行場所を切り替える引数を持たない
        for fn in (BotFactory.__init__, BotFactory.create, BotFactory.preflight):
            params = set(inspect.signature(fn).parameters)
            self.assertLessEqual(params, {"self", "store", "backend", "limits", "settings", "label",
                                          "refs", "game", "ref", "seed", "seat"}, fn.__name__)

    def test_backend_is_required(self):
        with self.assertRaises(ConfigError):
            BotFactory(self.store, None, RunLimits(), SandboxSettings())


class NameErrorsTest(PolicyTestBase):
    def test_unknown_kind(self):
        f = self.factory(FakeContainerBackend())
        bad = BotRef("python", "x", 1)  # type: ignore[arg-type]
        for call in (lambda: f.preflight([bad], "battlecats"), lambda: f.create(bad, "battlecats", 1, 0)):
            with self.assertRaises(ConfigError) as cm:
                call()
            self.assertIn("python", str(cm.exception))
            self.assertIn("builtin", str(cm.exception))
            self.assertIn("script", str(cm.exception))

    def test_unregistered_builtin_lists_choices(self):
        backend = FakeContainerBackend()
        f = self.factory(backend)
        with self.assertRaises(ConfigError) as cm:
            f.preflight([BotRef("builtin", "nobody", 1)], "battlecats")
        self.assertIn("nobody", str(cm.exception))
        self.assertIn("rush", str(cm.exception))
        with self.assertRaises(ConfigError):
            f.create(BotRef("builtin", "nobody", 1), "battlecats", 1, 0)

    def test_unregistered_script_rejected_before_docker_check(self):
        backend = FakeContainerBackend(status=UNAVAILABLE[0])
        with self.assertRaises(ConfigError) as cm:
            self.factory(backend).preflight([BotRef("script", "my_bot", 9)], "battlecats")
        self.assertIn("my_bot@9", str(cm.exception))
        self.assertEqual(backend.check_calls, 0)

    def test_unknown_game(self):
        with self.assertRaises(ConfigError):
            self.factory(FakeContainerBackend()).preflight([BotRef("builtin", "rush", 1)], "chess")


if __name__ == "__main__":
    unittest.main()
