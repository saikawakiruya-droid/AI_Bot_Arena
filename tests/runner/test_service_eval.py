"""窓口(ArenaRunner)の総当たりと改善前後の評価のテスト(1.4, 2.7, 6.4, 6.5, 6.6, 9.1, 9.7)。

偽のコンテナ部品(テストが書いた信頼できるソースを同じプロセスで動かす応答)と一時保存先を使う。
"""
import json
import pathlib
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import FakeContainerBackend, SourceResponder

from arena_runner import ArenaRunner
from arena_runner.errors import ConfigError, LimitExceededError, SandboxUnavailableError
from arena_runner.evaluator import DecisionRule, Evaluator
from arena_runner.metrics import BotMetrics, PairedDiff
from arena_runner.sandbox.protocol import DockerState, DockerStatus
from arena_runner.service import EvaluationReport, TournamentReport
from arena_runner.settings import RunLimits
from arena_runner.types import BotRef

IDLE_SRC = "def decide(obs):\n    return {'action': 'wait'}\n"
RUSH_SRC = ("class Bot:\n    def decide(self, obs):\n        if obs['money'] >= 50:\n"
            "            return {'action': 'spawn', 'unit': 'swordsman'}\n        return {'action': 'wait'}\n")
RULE = DecisionRule(min_holdout_pairs=4)
NOT_INSTALLED = DockerStatus(DockerState.NOT_INSTALLED, None, "Docker が見つかりません。",
                             "Docker Desktop を導入してください。")
RUSH = BotRef("builtin", "rush", 1)
IDLE = BotRef("builtin", "idle", 1)


def write_conditions(path, warn=20, game="battlecats"):
    data = {"id": f"{game}-test", "game": game,
            "dev": {"opponents": ["builtin:idle@1", "builtin:rush@1"], "scenarios": ["basic"], "seeds": [1, 2]},
            "holdout": {"opponents": ["builtin:rush@1"], "scenarios": ["basic"], "seeds": [9001, 9002]},
            "holdout_reuse_warn": warn}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class EvalBase(unittest.TestCase):
    def setUp(self):
        self.data = helpers.temp_dir(self)
        self.cond = write_conditions(self.data / "cond.json")
        self.backend = FakeContainerBackend(session_responder=lambda spec: SourceResponder())
        self.runner = self.make_runner(self.backend)
        self.v1 = self.runner.register_script("my_bot", IDLE_SRC)
        self.v2 = self.runner.register_script("my_bot", RUSH_SRC, parent=1)

    def make_runner(self, backend, limits=RunLimits()):
        runner = ArenaRunner(data_dir=self.data, backend=backend, limits=limits)
        self.addCleanup(runner.close)
        return runner

    def count(self, table):
        return self.runner.store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class EvaluateReportTest(EvalBase):
    def test_report_has_verdict_metrics_and_dev_replays(self):
        rep = self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=self.cond, rule=RULE)
        self.assertIsInstance(rep, EvaluationReport)
        self.assertEqual((rep.before, rep.after), (self.v1, self.v2))
        self.assertEqual(rep.verdict, "adopt")
        self.assertTrue(rep.reasons_ja)
        self.assertEqual(rep.condition_set_id, "battlecats-test")
        self.assertEqual(rep.matches, 2 * (2 * 1 * 2 * 2) + 2 * (1 * 1 * 2 * 2))
        self.assertFalse(rep.truncated)
        self.assertIsInstance(rep.holdout, PairedDiff)
        self.assertEqual(rep.holdout.pairs, 4)
        for side in ("before", "after"):
            self.assertIsInstance(rep.dev_metrics[side], BotMetrics)
            self.assertIsInstance(rep.holdout_metrics[side], BotMetrics)
        self.assertEqual(rep.holdout_metrics["after"].games, 4)
        # 開発用の試合は記録とリプレイの場所を持つ
        self.assertEqual(len(rep.dev_records), 16)
        self.assertTrue(all(r.spec.split == "dev" for r in rep.dev_records))
        self.assertEqual(len(rep.replay_paths), 16)
        for p in rep.replay_paths:
            self.assertTrue(pathlib.Path(p).is_file())
        self.assertIn("basic", rep.fingerprints)

    def test_holdout_details_are_not_in_report_or_disk(self):
        rep = self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=self.cond, rule=RULE)
        # 未使用条件の試合(シード・リプレイ)は報告に出ない(集計の数値だけ)
        self.assertFalse(any(r.spec.seed in (9001, 9002) or r.spec.split == "holdout" for r in rep.dev_records))
        self.assertFalse(hasattr(rep, "records"))
        self.assertFalse(any("holdout" in pathlib.Path(p).parts for p in rep.replay_paths))
        rows = self.runner.store.conn.execute(
            "SELECT replay_path FROM matches WHERE split = 'holdout'").fetchall()
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r[0] is None for r in rows))
        files = list((self.data / "replays").rglob("*.jsonl"))
        self.assertEqual(len(files), 16)

    def test_saved_evaluation_reproduces_decision(self):
        rep = self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=self.cond, rule=RULE)
        store = self.runner.store
        info = store.get_decision(rep.decision_id)
        self.assertEqual(info.evaluation_id, rep.evaluation_id)
        self.assertEqual(info.verdict, rep.verdict)
        self.assertEqual(info.reasons_ja, rep.reasons_ja)
        records = store.load_records(rep.evaluation_id)
        self.assertEqual(len(records), rep.matches)
        again = Evaluator().decide(records, self.v1, self.v2, False, RULE)
        self.assertEqual((again.verdict, again.reasons_ja), (rep.verdict, rep.reasons_ja))
        hist = self.runner.history("my_bot")
        self.assertEqual(hist[-1].decision_id, rep.decision_id)
        fps = json.loads(store.conn.execute("SELECT fingerprints_json FROM evaluations WHERE id = ?",
                                            (rep.evaluation_id,)).fetchone()[0])
        self.assertEqual(fps, rep.fingerprints)
        self.assertEqual(self.runner.adopt(rep.decision_id), self.v2)

    def test_before_defaults_to_adopted_version(self):
        with self.assertRaises(ConfigError) as cm:
            self.runner.evaluate("battlecats", self.v2, conditions=self.cond, rule=RULE)
        self.assertIn("採用中の版", str(cm.exception))
        self.assertEqual(self.count("evaluations"), 0)
        first = self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=self.cond, rule=RULE)
        self.runner.adopt(first.decision_id)
        v3 = self.runner.register_script("my_bot", RUSH_SRC + "# 改良\n", parent=2)
        rep = self.runner.evaluate("battlecats", v3, conditions=self.cond, rule=RULE)
        self.assertEqual(rep.before, self.v2)
        self.assertEqual(rep.after, v3)

    def test_default_conditions_file_is_used(self):
        rep = self.runner.evaluate("battlecats", RUSH, before=IDLE)
        self.assertEqual(rep.condition_set_id, "battlecats-v1")
        self.assertEqual(rep.matches, 200)
        self.assertIn(rep.verdict, ("adopt", "reject", "inconclusive"))
        self.assertEqual(self.backend.started_specs, [])

    def test_holdout_reuse_warning(self):
        cond = write_conditions(self.data / "warn.json", warn=1)
        first = self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=cond, rule=RULE)
        self.assertEqual(first.warnings_ja, [])
        second = self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=cond, rule=RULE)
        self.assertEqual(len(second.warnings_ja), 1)
        self.assertIn("入れ替え", second.warnings_ja[0])
        self.assertIn("2", second.warnings_ja[0])

    def test_cleanup_is_called_before_and_after_container_runs(self):
        self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=self.cond, rule=RULE)
        self.assertEqual(len(self.backend.cleanup_calls), 2)
        self.assertIsNone(self.backend.cleanup_calls[0])
        label = self.backend.cleanup_calls[1]
        self.assertIsNotNone(label)
        self.assertTrue(all(s.label == label for s in self.backend.started_specs))
        self.assertTrue(all(s.closed for s in self.backend.sessions))

    def test_conditions_for_other_game_are_rejected(self):
        cond = write_conditions(self.data / "clash.json", game="clash")
        with self.assertRaises(ConfigError) as cm:
            self.runner.evaluate("battlecats", self.v2, before=self.v1, conditions=cond, rule=RULE)
        self.assertIn("clash", str(cm.exception))


class PreflightTest(EvalBase):
    def assert_nothing_happened(self, backend):
        self.assertEqual(backend.started_specs, [])
        self.assertEqual(self.count("evaluations"), 0)
        self.assertEqual(self.count("matches"), 0)
        self.assertEqual(self.count("decisions"), 0)
        self.assertFalse((self.data / "replays").exists())

    def test_docker_unavailable_rejects_scripts_before_any_match(self):
        backend = FakeContainerBackend(status=NOT_INSTALLED)
        runner = self.make_runner(backend)
        with self.assertRaises(SandboxUnavailableError) as cm:
            runner.evaluate("battlecats", self.v2, before=self.v1, conditions=self.cond, rule=RULE)
        self.assertIn("Docker", str(cm.exception))
        self.assertIn("1試合も始めません", str(cm.exception))
        self.assert_nothing_happened(backend)
        self.assertEqual(backend.cleanup_calls, [])
        with self.assertRaises(SandboxUnavailableError):
            runner.tournament("battlecats", [self.v2, RUSH], ["basic"], [1])
        self.assert_nothing_happened(backend)

    def test_unknown_names_are_rejected(self):
        with self.assertRaises(ConfigError):
            self.runner.evaluate("battlecats", BotRef("script", "nobody", 1), before=self.v1,
                                 conditions=self.cond, rule=RULE)
        with self.assertRaises(ConfigError):
            self.runner.tournament("battlecats", [RUSH, BotRef("builtin", "ghost", 1)], ["basic"], [1])
        with self.assertRaises(ConfigError):
            self.runner.tournament("nogame", [RUSH, IDLE], ["basic"], [1])
        self.assert_nothing_happened(self.backend)

    def test_limit_exceeded_rejects_before_any_match(self):
        runner = self.make_runner(self.backend, limits=RunLimits(max_matches=10))
        with self.assertRaises(LimitExceededError) as cm:
            runner.evaluate("battlecats", self.v2, before=self.v1, conditions=self.cond, rule=RULE)
        self.assertIn("24", str(cm.exception))
        with self.assertRaises(LimitExceededError):
            runner.tournament("battlecats", [RUSH, IDLE], ["basic", "short"], [1, 2, 3])
        self.assert_nothing_happened(self.backend)


class TournamentTest(EvalBase):
    def test_builtin_tournament_works_without_docker(self):
        backend = FakeContainerBackend(status=NOT_INSTALLED)
        runner = self.make_runner(backend)
        rep = runner.tournament("battlecats", [RUSH, IDLE], ["basic"], [1, 2])
        self.assertIsInstance(rep, TournamentReport)
        self.assertEqual(rep.matches, 4)
        self.assertFalse(rep.truncated)
        self.assertEqual(set(rep.metrics), {str(RUSH), str(IDLE)})
        self.assertEqual(rep.metrics[str(RUSH)].games, 4)
        self.assertEqual(rep.engine_errors, [])
        self.assertEqual(len(rep.replay_paths), 4)
        self.assertEqual(backend.check_calls, 0)
        self.assertEqual(backend.cleanup_calls, [])
        kind = runner.store.conn.execute(
            "SELECT kind, uses_holdout FROM evaluations WHERE id = ?", (rep.evaluation_id,)).fetchone()
        self.assertEqual(kind, ("tournament", 0))

    def test_script_tournament_uses_containers_and_cleans_up(self):
        rep = self.runner.tournament("battlecats", [self.v2, IDLE], ["basic"], [1])
        self.assertEqual(rep.matches, 2)
        self.assertEqual(len(self.backend.started_specs), 2)
        self.assertEqual(len(self.backend.cleanup_calls), 2)
        self.assertGreater(rep.metrics[str(self.v2)].score_rate, rep.metrics[str(IDLE)].score_rate)


if __name__ == "__main__":
    unittest.main()
