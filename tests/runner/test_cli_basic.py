"""CLI の状態確認・版の登録・版の一覧・採用の記録のテスト(4.1, 4.2, 12.1〜12.3)。

偽の部品を差し込んだ窓口(ArenaRunner)と一時保存先を使う。
"""
import contextlib
import io
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from fakes import AVAILABLE_STATUS, FakeContainerBackend

from arena_runner import ArenaRunner
from arena_runner.cli import main
from arena_runner.sandbox.protocol import DockerState, DockerStatus
from arena_runner.store import EvaluationRow

SOURCE_V1 = "def decide(obs):\n    return {'action': 'wait'}\n"
SOURCE_V2 = "def decide(obs):\n    return {'action': 'spawn', 'unit': 'swordsman'}\n"

STATUSES = {
    DockerState.NOT_INSTALLED: DockerStatus(
        DockerState.NOT_INSTALLED, None, "Docker が見つかりません。",
        "Docker Desktop を導入してから `python runner/run.py check` で確認してください。"),
    DockerState.DAEMON_DOWN: DockerStatus(
        DockerState.DAEMON_DOWN, None, "Docker は導入済みですが動いていません。", "Docker Desktop を起動してください。"),
    DockerState.IMAGE_MISSING: DockerStatus(
        DockerState.IMAGE_MISSING, "24.0.7", "実行用イメージ python:3.12-slim がありません。",
        "`docker pull python:3.12-slim` を実行してください。"),
    DockerState.AVAILABLE: AVAILABLE_STATUS,
}


class _Decision:
    def __init__(self, verdict):
        self.verdict = verdict
        self.reasons_ja = [f"理由: {verdict}"]
        self.rule = {}
        self.dev = self.holdout = self.before_metrics = self.after_metrics = None


class CliBase(unittest.TestCase):
    def setUp(self):
        self.tmp = helpers.temp_dir(self)
        self.backend = FakeContainerBackend()
        self.runner = self.make_runner(self.backend)

    def make_runner(self, backend):
        runner = ArenaRunner(data_dir=self.tmp / "data", backend=backend)
        self.addCleanup(runner.close)
        return runner

    def run_cli(self, argv, runner=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv, runner=self.runner if runner is None else runner)
        return code, out.getvalue(), err.getvalue()

    def write(self, name, text):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def assert_error(self, code, out, err, *words):
        self.assertNotEqual(code, 0)
        self.assertIn("エラー", err)
        self.assertIn("次の操作", err)
        for w in words:
            self.assertIn(w, err)


class CheckTest(CliBase):
    def test_check_shows_each_state_in_japanese(self):
        labels = {DockerState.NOT_INSTALLED: "未導入", DockerState.DAEMON_DOWN: "動いていない",
                  DockerState.IMAGE_MISSING: "未取得", DockerState.AVAILABLE: "使用可能"}
        for state, status in STATUSES.items():
            with self.subTest(state=state):
                code, out, err = self.run_cli(["check"], runner=self.make_runner(FakeContainerBackend(status=status)))
                self.assertEqual(code, 0)
                self.assertIn(labels[state], out)
                self.assertIn(status.message_ja, out)
                if state is DockerState.AVAILABLE:
                    self.assertNotIn("次の操作", out)
                else:
                    self.assertIn("次の操作", out)
                    self.assertIn(status.hint_ja, out)
                    self.assertIn("Docker Desktop", out)
                    self.assertIn("WSL2", out)
                    self.assertIn("docker pull python:3.12-slim", out)

    def test_check_does_not_create_store(self):
        code, _, _ = self.run_cli(["check"])
        self.assertEqual(code, 0)
        self.assertFalse((self.tmp / "data").exists())


class RegisterAndVersionsTest(CliBase):
    def test_register_new_and_duplicate(self):
        f1 = self.write("bot1.py", SOURCE_V1)
        code, out, err = self.run_cli(["register", "my_bot", str(f1), "--note", "最初"])
        self.assertEqual(code, 0, err)
        self.assertIn("script:my_bot@1", out)
        self.assertIn("登録しました", out)
        code, out, _ = self.run_cli(["register", "my_bot", str(f1)])
        self.assertEqual(code, 0)
        self.assertIn("script:my_bot@1", out)
        self.assertIn("同じ内容", out)
        f2 = self.write("bot2.py", SOURCE_V2)
        code, out, _ = self.run_cli(["register", "my_bot", str(f2), "--parent", "1"])
        self.assertEqual(code, 0)
        self.assertIn("script:my_bot@2", out)

    def test_versions_lists_versions_adopted_and_history(self):
        v1 = self.runner.register_script("my_bot", SOURCE_V1, note="最初")
        v2 = self.runner.register_script("my_bot", SOURCE_V2, parent=1, note="突撃")
        ev = EvaluationRow(kind="compare", game="battlecats", condition_set_id="battlecats-v1", uses_holdout=True,
                           before=v1, after=v2)
        did = self.runner.store.decision_id(self.runner.store.save_evaluation(ev, [], _Decision("adopt")))
        self.runner.adopt(did)
        code, out, err = self.run_cli(["versions", "my_bot"])
        self.assertEqual(code, 0, err)
        for word in ("script:my_bot@1", "script:my_bot@2", "採用中", "突撃", "履歴", f"判定 {did}", "採用"):
            self.assertIn(word, out)

    def test_versions_of_unknown_bot(self):
        code, out, _ = self.run_cli(["versions", "nobody"])
        self.assertEqual(code, 0)
        self.assertIn("登録されていません", out)

    def test_register_errors(self):
        code, out, err = self.run_cli(["register", "my_bot", str(self.tmp / "missing.py")])
        self.assert_error(code, out, err, "missing.py")
        f1 = self.write("bot1.py", SOURCE_V1)
        code, out, err = self.run_cli(["register", "bad name!", str(f1)])
        self.assert_error(code, out, err, "名前")
        code, out, err = self.run_cli(["register", "my_bot", str(f1), "--parent", "9"])
        self.assert_error(code, out, err, "元にした版")


class AdoptTest(CliBase):
    def setUp(self):
        super().setUp()
        self.v1 = self.runner.register_script("my_bot", SOURCE_V1)
        self.v2 = self.runner.register_script("my_bot", SOURCE_V2, parent=1)

    def save(self, verdict):
        ev = EvaluationRow(kind="compare", game="battlecats", condition_set_id="battlecats-v1", uses_holdout=True,
                           before=self.v1, after=self.v2)
        return self.runner.store.decision_id(self.runner.store.save_evaluation(ev, [], _Decision(verdict)))

    def test_adopt_success(self):
        did = self.save("adopt")
        code, out, err = self.run_cli(["adopt", str(did)])
        self.assertEqual(code, 0, err)
        self.assertIn("script:my_bot@2", out)
        self.assertIn("採用中", out)
        self.assertEqual(self.runner.adopted("my_bot"), self.v2)

    def test_adopt_rejected(self):
        did = self.save("reject")
        code, out, err = self.run_cli(["adopt", str(did)])
        self.assert_error(code, out, err, "採用できません")
        code, out, err = self.run_cli(["adopt", "999"])
        self.assert_error(code, out, err, "判定 999")
        self.assertIsNone(self.runner.adopted("my_bot"))


class ArgumentErrorTest(CliBase):
    def test_bad_arguments_are_japanese_and_nonzero(self):
        for argv in (["adopt", "abc"], ["register", "my_bot"], ["nosuch"], ["versions"]):
            with self.subTest(argv=argv):
                code, out, err = self.run_cli(argv)
                self.assert_error(code, out, err, "引数")
                self.assertIn("--help", err)

    def test_no_command_shows_usage(self):
        code, out, err = self.run_cli([])
        self.assertEqual(code, 0)
        self.assertIn("check", out)
        self.assertFalse((self.tmp / "data").exists())

    def test_help_exits_zero(self):
        code, out, _ = self.run_cli(["--help"])
        self.assertEqual(code, 0)
        for cmd in ("check", "register", "versions", "adopt"):
            self.assertIn(cmd, out)

    def test_data_dir_option_without_injected_runner(self):
        data = self.tmp / "other"
        f1 = self.write("bot1.py", SOURCE_V1)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--data-dir", str(data), "register", "my_bot", str(f1)])
        self.assertEqual(code, 0, err.getvalue())
        self.assertTrue((data / "runner.sqlite3").is_file())


if __name__ == "__main__":
    unittest.main()
