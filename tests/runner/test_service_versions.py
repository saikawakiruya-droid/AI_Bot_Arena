"""窓口(ArenaRunner)の版の登録・一覧・採用のテスト(10.1〜10.4)。

一時保存先と偽のコンテナ部品を使う。Docker は使わない。
"""
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import FakeContainerBackend

from arena_runner import ArenaRunner
from arena_runner.builtin_bots import BUILTIN, IdleBot, get_builtin
from arena_runner.errors import ConfigError
from arena_runner.store import EvaluationRow, Store, VersionInfo
from arena_runner.types import BotRef

SOURCE_V1 = "def decide(obs):\n    return {'action': 'wait'}\n"
SOURCE_V2 = "def decide(obs):\n    return {'action': 'spawn', 'unit': 'swordsman'}\n"


class _Decision:
    """保存に使う判定の代わり(Store.save_evaluation が読む属性だけを持つ)。"""

    def __init__(self, verdict):
        self.verdict = verdict
        self.reasons_ja = [f"理由: {verdict}"]
        self.rule = {"min_holdout_pairs": 20}
        self.dev = self.holdout = self.before_metrics = self.after_metrics = None


class ServiceBase(unittest.TestCase):
    def setUp(self):
        self.data = helpers.temp_dir(self)
        self.backend = FakeContainerBackend()
        self.runner = ArenaRunner(data_dir=self.data, backend=self.backend)
        self.addCleanup(self.runner.close)

    def save_decision(self, before, after, verdict):
        ev = EvaluationRow(kind="compare", game="battlecats", condition_set_id="battlecats-v1", uses_holdout=True,
                           before=before, after=after)
        eid = self.runner.store.save_evaluation(ev, [], _Decision(verdict))
        return self.runner.store.decision_id(eid)


class RegisterTest(ServiceBase):
    def test_register_script_numbers_versions(self):
        v1 = self.runner.register_script("my_bot", SOURCE_V1, note="最初")
        v2 = self.runner.register_script("my_bot", SOURCE_V2, parent=1, note="突撃")
        self.assertEqual(v1, BotRef("script", "my_bot", 1))
        self.assertEqual(v2, BotRef("script", "my_bot", 2))
        infos = self.runner.versions("my_bot")
        self.assertEqual([i.ref for i in infos], [v1, v2])
        self.assertIsInstance(infos[0], VersionInfo)
        self.assertEqual(infos[1].parent, 1)
        self.assertEqual(infos[1].note, "突撃")

    def test_same_source_returns_existing_version(self):
        v1 = self.runner.register_script("my_bot", SOURCE_V1)
        again = self.runner.register_script("my_bot", SOURCE_V1, note="同じ")
        self.assertEqual(again, v1)
        self.assertEqual(len(self.runner.versions("my_bot")), 1)

    def test_register_errors_are_japanese(self):
        with self.assertRaises(ConfigError) as cm:
            self.runner.register_script("bad name!", SOURCE_V1)
        self.assertIn("名前", str(cm.exception))
        with self.assertRaises(ConfigError) as cm:
            self.runner.register_script("my_bot", SOURCE_V1, parent=7)
        self.assertIn("元にした版", str(cm.exception))

    def test_register_does_not_start_containers(self):
        self.runner.register_script("my_bot", SOURCE_V1)
        self.assertEqual(self.backend.started_specs, [])
        self.assertEqual(self.backend.check_calls, 0)

    def test_records_survive_reopen(self):
        v1 = self.runner.register_script("my_bot", SOURCE_V1)
        self.runner.close()
        reopened = ArenaRunner(data_dir=self.data, backend=self.backend)
        self.addCleanup(reopened.close)
        self.assertEqual([i.ref for i in reopened.versions("my_bot")], [v1])


class BuiltinRegisterTest(ServiceBase):
    def tearDown(self):
        BUILTIN["battlecats"].pop("svc_idle", None)

    def test_register_trusted_builtin(self):
        ref = self.runner.register_builtin("battlecats", "svc_idle", 2, IdleBot)
        self.assertEqual(ref, BotRef("builtin", "svc_idle", 2))
        self.assertEqual(get_builtin("battlecats", "svc_idle", 2).version, 2)
        with self.assertRaises(ConfigError):
            self.runner.register_builtin("battlecats", "svc_idle", 3, IdleBot)


class AdoptTest(ServiceBase):
    def setUp(self):
        super().setUp()
        self.v1 = self.runner.register_script("my_bot", SOURCE_V1)
        self.v2 = self.runner.register_script("my_bot", SOURCE_V2, parent=1)

    def test_adopt_decision_marks_adopted_version(self):
        self.assertIsNone(self.runner.adopted("my_bot"))
        did = self.save_decision(self.v1, self.v2, "adopt")
        ref = self.runner.adopt(did)
        self.assertEqual(ref, self.v2)
        self.assertEqual(self.runner.adopted("my_bot"), self.v2)
        flags = {i.ref: i.adopted for i in self.runner.versions("my_bot")}
        self.assertEqual(flags, {self.v1: False, self.v2: True})
        hist = self.runner.history("my_bot")
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0].decision_id, did)
        self.assertTrue(hist[0].adopted)

    def test_only_adopt_decisions_can_be_adopted(self):
        for verdict in ("reject", "inconclusive"):
            with self.subTest(verdict=verdict):
                did = self.save_decision(self.v1, self.v2, verdict)
                with self.assertRaises(ConfigError) as cm:
                    self.runner.adopt(did)
                self.assertIn("採用できません", str(cm.exception))
                self.assertIsNotNone(cm.exception.hint_ja)
        self.assertIsNone(self.runner.adopted("my_bot"))

    def test_unknown_decision_is_japanese_error(self):
        with self.assertRaises(ConfigError) as cm:
            self.runner.adopt(999)
        self.assertIn("判定 999", str(cm.exception))

    def test_builtin_after_cannot_be_adopted(self):
        did = self.save_decision(self.v1, BotRef("builtin", "rush", 1), "adopt")
        with self.assertRaises(ConfigError):
            self.runner.adopt(did)


class LazyStoreTest(unittest.TestCase):
    def test_docker_status_does_not_create_store(self):
        data = helpers.temp_dir(self) / "data"
        backend = FakeContainerBackend()
        runner = ArenaRunner(data_dir=data, backend=backend)
        self.addCleanup(runner.close)
        self.assertTrue(runner.docker_status().available)
        self.assertFalse(data.exists())
        self.assertIsInstance(runner.store, Store)
        self.assertTrue(data.exists())


if __name__ == "__main__":
    unittest.main()
