"""実例(play-console/examples)のプレイ記録を、README に書いたコマンドと同じ条件で再生成して一致を確かめる。

11.2, 11.3, 11.4。実例の再生成コマンドは EXAMPLE_COMMANDS が正(README にも同じ文字列を書く)。
"""
import io
import os
import re
import shlex
import tempfile
import unittest

import helpers
from play_console import cli

EXAMPLES_DIR = helpers.CONSOLE_DIR / "examples"

# リポジトリのルートで実行する再生成コマンド(README と同じ文字列)
EXAMPLE_COMMANDS = {
    "battlecats": "python play-console/play.py battlecats --scenario basic --max-ticks 200 --autopilot threshold "
                  "--script play-console/examples/battlecats_input.txt "
                  "--transcript play-console/examples/battlecats_transcript.txt",
    "clash": "python play-console/play.py clash --max-ticks 100 --autopilot script "
             "--script play-console/examples/clash_input.txt "
             "--transcript play-console/examples/clash_transcript.txt",
}

# 実例の入力が使うべき操作と、プレイ記録に出るべき文
REQUIRED_TEXT = {
    "battlecats": [
        "剣士を召喚しました", "盾兵を召喚しました", "弓兵を召喚しました",     # 各ユニットの召喚(成功)
        "収入アップできませんでした: 資金が足りません(必要 200円",           # 収入アップ(無効)
        "収入を上げました(収入 15)。資金 200→0",                         # 収入アップ(成功)
        "召喚できませんでした: 資金が足りません(必要 50円",                 # 召喚(無効)
        "待機しました",
        "ユニットの種類(候補: ",                                           # 引数の促し
    ],
    "clash": [
        "鉱山を建てました", "防衛塔を建てました", "壁を建てました",          # 各建物の建設(成功)
        "鉱山(ID 3)を強化しました(レベル 2)",                                            # 強化(成功)
        "兵士を訓練しました", "弓兵を訓練しました",                          # 各ユニットの訓練
        "兵士を出撃させました", "弓兵を出撃させました",                      # 各ユニットの出撃
        "待機しました",
        "建設できませんでした: 範囲の外です(建設できる範囲は x=0〜9",      # 範囲外
        "建設できませんでした: そのマスにはすでに建物があります",            # 占有
        "出撃できませんでした: 訓練済みのユニットがありません",              # 訓練なしの出撃
        "強化できませんでした: 指定した建物が見つかりません",                # 相手の建物の強化
        "入力エラー: 「xyz」は知らないコマンドです",
        "x座標(0〜19)> 9\ny座標(0〜11)> 4",                               # 引数の促し
        "強化する建物のID(あなたの建物: ",
    ],
}


def _regenerate(game):
    """コマンドの --script をリポジトリ内の実例に、--transcript を一時ファイルに向けて実行する。"""
    argv = shlex.split(EXAMPLE_COMMANDS[game])
    assert argv[:2] == ["python", "play-console/play.py"], argv
    argv = argv[2:]
    with tempfile.TemporaryDirectory() as tmp:
        record = os.path.join(tmp, "transcript.txt")
        argv[argv.index("--script") + 1] = str(helpers.ROOT / argv[argv.index("--script") + 1])
        argv[argv.index("--transcript") + 1] = record
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(argv, stdin=io.StringIO(""), stdout=out, stderr=err)
        with open(record, encoding="utf-8", newline="") as f:
            return code, out.getvalue(), err.getvalue(), f.read()


def _stored(game):
    with open(EXAMPLES_DIR / f"{game}_transcript.txt", encoding="utf-8", newline="") as f:
        return f.read()


class ExampleTests(unittest.TestCase):
    def test_regenerated_transcript_matches_the_stored_example(self):
        for game in EXAMPLE_COMMANDS:
            with self.subTest(game=game):
                code, out, err, record = _regenerate(game)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(record, out)
                self.assertEqual(record, _stored(game))

    def test_example_shows_success_invalid_input_errors_events_and_result(self):
        for game in EXAMPLE_COMMANDS:
            with self.subTest(game=game):
                text = _stored(game)
                self.assertRegex(text, r"しました(\(.*\))?。資金 \d+→\d+")     # 成功と資金の変化
                self.assertRegex(text, r"できませんでした: ")                  # 無効とその理由
                self.assertGreaterEqual(len(set(re.findall(r"\n(\S+できませんでした: [^(]+)", text))), 2)
                self.assertRegex(text, r"入力エラー: 「\w+」は知らないコマンドです")  # 知らないコマンド
                self.assertIn("> 番号かコマンドを入力: help\n[操作一覧]", text)
                self.assertIn("> 番号かコマンドを入力: status\n==== tick 0 ", text)
                self.assertRegex(text, r"\[前回からの出来事\]\n  相手: ")      # イベント要約
                self.assertIn("(入力スクリプトが終わりました。以降は自動操縦(", text)
                self.assertRegex(text, r"\n  試合が終わりました\(tick \d+、")  # 決着
                self.assertRegex(text, r"\[試合結果\]\n結果: ")
                for phrase in REQUIRED_TEXT[game]:
                    self.assertIn(phrase, text)

    def test_example_files_have_no_absolute_paths(self):
        for game in EXAMPLE_COMMANDS:
            for name in (f"{game}_input.txt", f"{game}_transcript.txt"):
                with self.subTest(file=name):
                    with open(EXAMPLES_DIR / name, encoding="utf-8") as f:
                        text = f.read()
                    self.assertNotRegex(text, r"[A-Za-z]:[\\/]|/home/|/Users/|\\Users\\")

    def test_input_header_shows_the_regeneration_command(self):
        for game, command in EXAMPLE_COMMANDS.items():
            with self.subTest(game=game):
                with open(EXAMPLES_DIR / f"{game}_input.txt", encoding="utf-8") as f:
                    self.assertIn(command, f.read())


class ReadmeTests(unittest.TestCase):
    """操作ガイド(play-console/README.md)が実例の再生成コマンド・カタログのコスト・無効理由を正しく載せる。1.4, 11.1"""

    @classmethod
    def setUpClass(cls):
        with open(helpers.CONSOLE_DIR / "README.md", encoding="utf-8") as f:
            cls.text = f.read()

    def _row(self, command):
        """README の表で、コマンド `command` を書いた行。"""
        rows = [line for line in self.text.splitlines() if line.startswith("|") and f"`{command}`" in line]
        self.assertTrue(rows, f"README の表に `{command}` の行がありません")
        return rows[0]

    def test_readme_has_the_example_regeneration_commands(self):
        for command in EXAMPLE_COMMANDS.values():
            self.assertIn(command, self.text)

    def test_readme_costs_match_the_catalog(self):
        from play_console.games import get_game
        bc = get_game("battlecats").catalog_fn("basic")
        for unit, row in bc["units"].items():
            self.assertIn(f"{row['cost']}円", self._row(f"spawn {unit}"))
        up = bc["upgrade_income"]
        self.assertIn(f"{up['cost']}円", self._row("upgrade"))
        self.assertIn(f"+{up['step']}", self._row("upgrade"))
        self.assertIn(f"上限 {up['cap']}", self._row("upgrade"))
        cl = get_game("clash").catalog_fn("basic")
        for b, row in cl["buildings"].items():
            self.assertIn(f"{row['cost']}円", self._row(f"build {b} <x> <y>"))
        for u, row in cl["units"].items():
            self.assertIn(f"{row['train_cost']}円", self._row(f"train {u}"))
            self.assertIn("訓練済み", self._row(f"deploy {u} <x> <y>"))
        self.assertIn(f"{cl['upgrade']['cost_per_level']}円×現在のレベル", self._row("upgrade <建物ID>"))
        self.assertIn(f"最大レベル {cl['upgrade']['max_level']}", self._row("upgrade <建物ID>"))

    def test_readme_explains_every_invalid_reason_in_japanese(self):
        from arena_interface.validate import INVALID_REASONS
        from play_console.messages import REASON_TEXT
        for reason in INVALID_REASONS:
            with self.subTest(reason=reason):
                self.assertIn(f"`{reason}`", self.text)
                self.assertIn(REASON_TEXT[reason], self.text)

    def test_readme_covers_start_modes_screen_and_powershell(self):
        for phrase in ("python play-console/play.py battlecats", "python -m play_console",
                       "--script", "--autopilot", "--transcript", "--replay",
                       "[前回からの出来事]", "[盤面]", "[状態]", "[操作]", "[試合結果]", "凡例",
                       "chcp 65001", "$OutputEncoding", "Get-Content"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.text)


if __name__ == "__main__":
    unittest.main()
