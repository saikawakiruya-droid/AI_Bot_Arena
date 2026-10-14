"""Cli: 起動オプションの反映、モードの切り替え、起動時の指定の誤り、プレイ記録ファイル。"""
import io
import os
import subprocess
import sys
import tempfile
import unittest

import helpers
from play_console import cli

from arena_interface.replay import read_jsonl
from arena_interface.validate import validate_replay


class NoInput(io.StringIO):
    """疑似プレイで標準入力を読もうとしたら失敗させる(入力待ちで止まらないことの確認)。"""

    def readline(self, *a):
        raise AssertionError("疑似プレイで標準入力を読みました")


def _main(*argv, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), stdin=stdin if stdin is not None else NoInput(), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


class OptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _file(self, name, text=None):
        path = os.path.join(self.tmp.name, name)
        if text is not None:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        return path

    def test_options_are_reflected(self):
        replay = self._file("r.jsonl")
        code, out, err = _main("battlecats", "--side", "1", "--scenario", "decisive", "--seed", "9",
                               "--max-ticks", "12", "--opponent", "random", "--autopilot", "spawn",
                               "--replay", replay)
        self.assertEqual((code, err), (0, ""))
        for text in ("ゲーム: にゃんこ型(battlecats)", "あなたの陣営: 後手(1)", "相手の方針: random",
                     "シナリオ: decisive", "乱数シード: 9", "最大tick: 12", "あなた: 後手 ===="):
            self.assertIn(text, out)
        self.assertIn("> 番号かコマンドを入力: spawn swordsman\n", out)  # 自動操縦の行動
        self.assertIn("(終了 tick 12)", out)
        self.assertEqual(validate_replay(read_jsonl(replay)), [])
        self.assertIn(f"リプレイを保存しました: {replay}", out)

    def test_defaults(self):
        code, out, _ = _main("clash", "--autopilot", "wait", "--max-ticks", "5")
        self.assertEqual(code, 0)
        for text in ("あなたの陣営: 先手(0)", "相手の方針: script", "シナリオ: basic", "乱数シード: 1"):
            self.assertIn(text, out)

    def test_script_then_autopilot_is_pseudo_play(self):
        script = self._file("in.txt", "# 実例\nspawn swordsman\nupgrade\n")
        code, out, _ = _main("battlecats", "--script", script, "--autopilot", "threshold",
                             "--scenario", "short")
        self.assertEqual(code, 0)
        self.assertIn("> 番号かコマンドを入力: spawn swordsman\n剣士を召喚しました", out)
        self.assertIn("(入力スクリプトが終わりました。以降は自動操縦(threshold)で進めます)", out)
        self.assertIn("[試合結果]", out)
        self.assertNotIn("リプレイの保存先", out)  # 疑似プレイでは尋ねない

    def test_script_only_is_pseudo_play(self):
        script = self._file("in.txt", "wait\n")
        code, out, _ = _main("clash", "--script", script, "--max-ticks", "10")
        self.assertEqual(code, 0)
        self.assertIn("以降は待機で進めます", out)

    def test_without_script_or_autopilot_is_interactive(self):
        code, out, _ = _main("battlecats", "--scenario", "short", stdin=io.StringIO("wait\nquit\ny\n\n"))
        self.assertEqual(code, 0)
        self.assertIn("あなたが投了したため", out)
        self.assertIn("リプレイの保存先(空欄なら保存しない)> ", out)
        self.assertIn("リプレイは保存しませんでした。", out)

    def test_transcript_is_utf8_and_same_as_screen(self):
        script = self._file("in.txt", "spawn 剣士\nhelp\nfoo\n")
        path = self._file("transcript.txt")
        code, out, _ = _main("battlecats", "--script", script, "--scenario", "short", "--transcript", path)
        self.assertEqual(code, 0)
        with open(path, "rb") as f:
            data = f.read()
        self.assertEqual(data.decode("utf-8"), out)
        self.assertNotIn(b"\r\n", data)

    def test_interactive_transcript_contains_typed_input(self):
        path = self._file("t.txt")
        code, out, _ = _main("battlecats", "--scenario", "short", "--transcript", path,
                             stdin=io.StringIO("quit\ny\n\n"))
        self.assertEqual(code, 0)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("> 番号かコマンドを入力: quit\n投了しますか? (y/n)> y\n", text)


class InterruptTests(unittest.TestCase):
    def test_ctrl_c_prints_short_message_and_returns_130(self):
        class Interrupting(io.StringIO):
            def readline(self, *a):
                raise KeyboardInterrupt

        code, out, err = _main("battlecats", stdin=Interrupting())
        self.assertEqual(code, 130)
        self.assertEqual(err, "中断しました。\n")
        self.assertNotIn("Traceback", out + err)


class InvalidOptionTests(unittest.TestCase):
    def _assert_error(self, argv, *expected):
        code, out, err = _main(*argv)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        for text in expected:
            self.assertIn(text, err)

    def test_unknown_game(self):
        self._assert_error(["chess"], "ゲーム「chess」はありません", "battlecats, clash")

    def test_unknown_scenario(self):
        self._assert_error(["battlecats", "--scenario", "long"], "シナリオ「long」はありません",
                           "basic, short, decisive")
        self._assert_error(["clash", "--scenario", "decisive"], "basic, short, wide")

    def test_unknown_policy(self):
        self._assert_error(["clash", "--opponent", "threshold"], "方針「threshold」はありません",
                           "script, random, wait")
        self._assert_error(["battlecats", "--autopilot", "script"], "方針「script」はありません",
                           "threshold, random, spawn, wait")

    def test_bad_side(self):
        self._assert_error(["battlecats", "--side", "2"], "陣営「2」はありません", "0(先手), 1(後手)")

    def test_bad_numbers(self):
        self._assert_error(["battlecats", "--seed", "x"], "乱数シード", "整数")
        self._assert_error(["battlecats", "--max-ticks", "0"], "最大tick", "1以上")

    def test_unreadable_script(self):
        with tempfile.TemporaryDirectory() as d:
            self._assert_error(["battlecats", "--script", os.path.join(d, "none.txt")], "入力スクリプト",
                               "読めません")

    def test_missing_game(self):
        self._assert_error([], "ゲーム", "battlecats, clash")


class LauncherTests(unittest.TestCase):
    def test_play_script_runs_to_the_end(self):
        env = dict(os.environ, PYTHONIOENCODING="cp932")  # 標準出力の設定は起動直後に UTF-8 へ直す
        proc = subprocess.run([sys.executable, str(helpers.CONSOLE_DIR / "play.py"), "battlecats",
                               "--autopilot", "threshold", "--scenario", "short"],
                              capture_output=True, env=env, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        text = proc.stdout.decode("utf-8")
        self.assertIn("[試合結果]", text)
        self.assertIn("結果: ", text)


if __name__ == "__main__":
    unittest.main()
