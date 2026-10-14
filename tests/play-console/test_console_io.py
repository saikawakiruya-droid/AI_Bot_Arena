import io
import os
import sys
import tempfile
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console.console_io import Screen, configure_stdio


class ScreenTests(unittest.TestCase):
    def test_write_goes_to_screen_and_record(self):
        out, rec = io.StringIO(), io.StringIO()
        s = Screen(out, rec)
        s.write("資金 100")
        s.line("→ 次へ")
        s.line()
        self.assertEqual(out.getvalue(), "資金 100→ 次へ\n\n")
        self.assertEqual(rec.getvalue(), out.getvalue())

    def test_record_only_is_not_shown_on_screen(self):
        out, rec = io.StringIO(), io.StringIO()
        s = Screen(out, rec)
        s.write("> ")
        s.record_only("summon 0\n")
        self.assertEqual(out.getvalue(), "> ")
        self.assertEqual(rec.getvalue(), "> summon 0\n")

    def test_without_record(self):
        out = io.StringIO()
        s = Screen(out)
        s.line("こんにちは")
        s.record_only("記録だけ\n")
        self.assertEqual(out.getvalue(), "こんにちは\n")

    def test_record_file_is_utf8_with_lf(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.txt")
            out = io.StringIO()
            with open(path, "w", encoding="utf-8", newline="\n") as rec:
                s = Screen(out, rec)
                s.line("日本語の行")
                s.record_only("入力\n")
            with open(path, "rb") as f:
                data = f.read()
        self.assertEqual(data, "日本語の行\n入力\n".encode("utf-8"))


class ConfigureStdioTests(unittest.TestCase):
    def setUp(self):
        self._saved = (sys.stdout, sys.stderr)

    def tearDown(self):
        sys.stdout, sys.stderr = self._saved

    def test_sets_utf8_and_replace(self):
        out_buf, err_buf = io.BytesIO(), io.BytesIO()
        sys.stdout = io.TextIOWrapper(out_buf, encoding="ascii", errors="strict", newline="\n")
        sys.stderr = io.TextIOWrapper(err_buf, encoding="ascii", errors="strict", newline="\n")
        configure_stdio()
        for stream in (sys.stdout, sys.stderr):
            self.assertEqual(stream.encoding.lower().replace("-", ""), "utf8")
            self.assertEqual(stream.errors, "replace")
        # 表現できない文字(孤立サロゲート)でも例外にならず、置き換えて続ける
        sys.stdout.write("日本語\ud800おわり\n")
        sys.stdout.flush()
        self.assertEqual(out_buf.getvalue(), "日本語?おわり\n".encode("utf-8"))

    def test_streams_without_reconfigure_are_left_alone(self):
        out, err = io.StringIO(), io.StringIO()
        sys.stdout, sys.stderr = out, err
        configure_stdio()
        self.assertIs(sys.stdout, out)
        self.assertIs(sys.stderr, err)

    def test_stream_set_to_none(self):
        sys.stdout = None
        sys.stderr = None
        configure_stdio()


if __name__ == "__main__":
    unittest.main()
