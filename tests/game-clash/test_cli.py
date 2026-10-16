"""クラクラ型のルール文のファイルを JSON に変換するコマンドのテスト(要件 14.7、設計 ConvertCli)。

コマンドは別プロセスで、リポジトリの外の一時フォルダを作業フォルダにして実行する
(どこから実行しても契約のパッケージを読み込めることを確かめる)。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

import helpers  # sys.path の設定

from arena_interface.validate import validate_rule_bot  # noqa: E402
from clash_bots import parse_rules_ja  # noqa: E402

SCRIPT = helpers.ROOT / "game-clash" / "rules_to_json.py"
SAMPLE = helpers.ROOT / "game-clash" / "clash_bots" / "samples" / "rule_sample_ja.txt"
GOOD = "# サンプル\n資金が80円以上なら(2,1)に鉱山を建設\n敵の数が2体以上なら(3,4)に弓兵を出撃\n資金が30以上なら兵士を訓練\n"


def run(args, cwd):
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONIOENCODING", None)
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, env=env, timeout=60)


class TestCli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def write(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return p

    def test_stdout_when_no_output_given(self):
        src = self.write("r.txt", GOOD)
        p = run([src], cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        out = p.stdout.decode("utf-8")
        doc = json.loads(out)
        self.assertEqual(doc, parse_rules_ja(GOOD))
        self.assertEqual(validate_rule_bot(doc), [])
        self.assertIn("\n  ", out)  # 整形されている

    def test_output_file(self):
        src = self.write("r.txt", GOOD)
        dst = os.path.join(self.tmp, "out.json")
        p = run([src, "-o", dst], cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        with open(dst, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(json.loads(text), parse_rules_ja(GOOD))
        self.assertIn("mine", text)
        self.assertEqual(p.stdout, b"")

    def test_same_input_same_output(self):
        src = self.write("r.txt", GOOD)
        self.assertEqual(run([src], cwd=self.tmp).stdout, run([src], cwd=self.tmp).stdout)

    def test_utf8_with_bom(self):
        src = self.write("bom.txt", b"\xef\xbb\xbf" + GOOD.encode("utf-8"))
        p = run([src], cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        self.assertEqual(json.loads(p.stdout.decode("utf-8")), parse_rules_ja(GOOD))

    def test_rejection(self):
        src = self.write("bad.txt", "資金が50以上なら兵士を訓練\n体力が3以上なら突撃\n")
        dst = os.path.join(self.tmp, "out.json")
        p = run([src, "-o", dst], cwd=self.tmp)
        self.assertEqual(p.returncode, 1)
        err = p.stderr.decode("utf-8")
        for s in ("2行目", "体力", "突撃", "使える変数", "使える行動"):
            self.assertIn(s, err)
        self.assertFalse(os.path.exists(dst))
        self.assertEqual(p.stdout, b"")

    def test_unreadable_files(self):
        missing = os.path.join(self.tmp, "nothing.txt")
        p = run([missing], cwd=self.tmp)
        self.assertEqual(p.returncode, 2)
        self.assertIn("読めません", p.stderr.decode("utf-8"))
        not_utf8 = self.write("sjis.txt", "資金が50以上なら待機".encode("cp932"))
        self.assertEqual(run([not_utf8], cwd=self.tmp).returncode, 2)
        self.assertEqual(run([self.tmp], cwd=self.tmp).returncode, 2)  # フォルダ

    def test_unwritable_output(self):
        src = self.write("r.txt", GOOD)
        p = run([src, "-o", self.tmp], cwd=self.tmp)  # 出力先がフォルダ
        self.assertEqual(p.returncode, 2)
        self.assertIn("書けません", p.stderr.decode("utf-8"))

    def test_sample_converts(self):
        p = run([str(SAMPLE)], cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        self.assertEqual(validate_rule_bot(json.loads(p.stdout.decode("utf-8"))), [])


if __name__ == "__main__":
    unittest.main()
