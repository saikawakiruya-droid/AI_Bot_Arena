"""CLI の総当たり・評価のコマンドと README のテスト(1.4, 12.1〜12.3)。

偽の部品を差し込んだ窓口と一時保存先を使う。
"""
import contextlib
import io
import json
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import FakeContainerBackend, SourceResponder

from arena_runner import ArenaRunner
from arena_runner.cli import main
from arena_runner.sandbox.protocol import DockerState, DockerStatus

RUSH_SRC = ("def decide(obs):\n    if obs['money'] >= 50:\n"
            "        return {'action': 'spawn', 'unit': 'swordsman'}\n    return {'action': 'wait'}\n")
NOT_INSTALLED = DockerStatus(DockerState.NOT_INSTALLED, None,
                             "Docker が見つかりません。AI生成ボットは Docker のコンテナの中でしか実行しません。",
                             "Docker Desktop を導入してから `python runner/run.py check` で確認してください。")


class CliRunBase(unittest.TestCase):
    def setUp(self):
        self.tmp = helpers.temp_dir(self)
        self.cond = self.tmp / "cond.json"
        self.cond.write_text(json.dumps({
            "id": "battlecats-cli", "game": "battlecats",
            "dev": {"opponents": ["builtin:idle@1", "builtin:rush@1"], "scenarios": ["basic"], "seeds": [1, 2]},
            "holdout": {"opponents": ["builtin:rush@1"], "scenarios": ["basic"], "seeds": [9001, 9002]}}),
            encoding="utf-8")

    def make_runner(self, status=None):
        kwargs = {"session_responder": lambda spec: SourceResponder()}
        if status is not None:
            kwargs["status"] = status
        self.backend = FakeContainerBackend(**kwargs)
        runner = ArenaRunner(data_dir=self.tmp / "data", backend=self.backend)
        self.addCleanup(runner.close)
        return runner

    def run_cli(self, argv, runner):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv, runner=runner)
        return code, out.getvalue(), err.getvalue()


class TournamentCommandTest(CliRunBase):
    def test_builtin_tournament_summary(self):
        runner = self.make_runner(NOT_INSTALLED)
        code, out, err = self.run_cli(["tournament", "--game", "battlecats", "--bots", "builtin:rush@1",
                                       "builtin:idle@1", "--scenarios", "basic", "--seeds", "1", "2"], runner)
        self.assertEqual(code, 0, err)
        for word in ("総当たり", "試合数 4", "builtin:rush@1", "builtin:idle@1", "得点率", "95%区間", "リプレイ"):
            self.assertIn(word, out)
        self.assertEqual(self.backend.check_calls, 0)

    def test_default_scenarios_and_seeds(self):
        runner = self.make_runner()
        code, out, err = self.run_cli(["tournament", "--game", "clash", "--bots", "builtin:turtle@1",
                                       "builtin:raider@1"], runner)
        self.assertEqual(code, 0, err)
        self.assertIn("試合数 18", out)   # 3シナリオ × 3シード × 両陣営

    def test_script_without_docker_is_rejected(self):
        runner = self.make_runner(NOT_INSTALLED)
        ref = runner.register_script("my_bot", RUSH_SRC)
        code, out, err = self.run_cli(["tournament", "--game", "battlecats", "--bots", str(ref), "builtin:idle@1",
                                       "--scenarios", "basic", "--seeds", "1"], runner)
        self.assertEqual(code, 2)
        self.assertIn("Docker", err)
        self.assertIn("1試合も始めません", err)
        self.assertIn("次の操作", err)
        self.assertEqual(self.backend.started_specs, [])

    def test_bad_arguments(self):
        runner = self.make_runner()
        cases = [
            (["tournament", "--game", "battlecats", "--bots", "rush", "idle"], "表記"),
            (["tournament", "--game", "battlecats", "--bots", "builtin:rush@1", "builtin:ghost@1"], "ghost"),
            (["tournament", "--game", "nogame", "--bots", "builtin:rush@1", "builtin:idle@1"], "nogame"),
            (["tournament", "--game", "battlecats", "--bots", "builtin:rush@1", "builtin:idle@1",
              "--seeds", "x"], "引数"),
            (["tournament", "--bots", "builtin:rush@1", "builtin:idle@1"], "引数"),
        ]
        for argv, word in cases:
            with self.subTest(argv=argv):
                code, out, err = self.run_cli(argv, runner)
                self.assertNotEqual(code, 0)
                self.assertIn(word, err)
                self.assertIn("次の操作", err)


class EvaluateCommandTest(CliRunBase):
    def test_builtin_evaluate_summary(self):
        runner = self.make_runner(NOT_INSTALLED)
        code, out, err = self.run_cli(["evaluate", "--game", "battlecats", "--after", "builtin:rush@1",
                                       "--before", "builtin:idle@1", "--conditions", str(self.cond)], runner)
        self.assertEqual(code, 0, err)
        for word in ("評価", "試合数 24", "判定", "理由", "未使用条件", "開発用", "得点率", "95%区間", "battlecats-cli"):
            self.assertIn(word, out)
        self.assertTrue(any(v in out for v in ("採用", "却下", "判定不能")))

    def test_script_evaluate_and_adopt_hint(self):
        runner = self.make_runner()
        v1 = runner.register_script("my_bot", "def decide(obs):\n    return {'action': 'wait'}\n")
        v2 = runner.register_script("my_bot", RUSH_SRC, parent=1)
        code, out, err = self.run_cli(["evaluate", "--game", "battlecats", "--after", str(v2), "--before", str(v1),
                                       "--conditions", str(self.cond)], runner)
        self.assertEqual(code, 0, err)
        self.assertIn(str(v1), out)
        self.assertIn(str(v2), out)

    def test_evaluate_without_docker_is_rejected(self):
        runner = self.make_runner(NOT_INSTALLED)
        v1 = runner.register_script("my_bot", "def decide(obs):\n    return {'action': 'wait'}\n")
        v2 = runner.register_script("my_bot", RUSH_SRC, parent=1)
        code, out, err = self.run_cli(["evaluate", "--game", "battlecats", "--after", str(v2), "--before", str(v1),
                                       "--conditions", str(self.cond)], runner)
        self.assertEqual(code, 2)
        self.assertIn("Docker", err)
        self.assertIn("次の操作", err)
        self.assertEqual(runner.store.conn.execute("SELECT COUNT(*) FROM evaluations").fetchone()[0], 0)

    def test_evaluate_without_before_or_adopted(self):
        runner = self.make_runner()
        v1 = runner.register_script("my_bot", RUSH_SRC)
        code, out, err = self.run_cli(["evaluate", "--game", "battlecats", "--after", str(v1),
                                       "--conditions", str(self.cond)], runner)
        self.assertEqual(code, 2)
        self.assertIn("採用中の版", err)
        self.assertIn("--before", err)


class HelpAndReadmeTest(unittest.TestCase):
    def test_help_lists_all_commands(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--help"]), 0)
        for cmd in ("check", "register", "versions", "tournament", "evaluate", "adopt"):
            self.assertIn(cmd, out.getvalue())

    def test_readme_documents_setup_commands_and_limits(self):
        text = (helpers.RUNNER_DIR / "README.md").read_text(encoding="utf-8")
        for word in ("Docker Desktop", "WSL2", "docker pull python:3.12-slim", "python runner/run.py check",
                     "register", "versions", "tournament", "evaluate", "adopt", "カーネル", "--network none",
                     "隔離", "限界", "--data-dir"):
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
