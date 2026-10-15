"""版の解析と互換判定(arena_interface.version)と、header・summary・ルールボット定義への適用。"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import SCHEMA_VERSION  # noqa: E402
from arena_interface import version  # noqa: E402

OK = ("0.1", "0.0")
BAD = ("0.2", "1.0", "0.1.0", "1", "x", " 0.1", "0.1 ", "+0.1", "0.-1", "", 0.1, None, 1, True, ["0", "1"])


class ParseTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(version.parse_version("0.1"), (0, 1))
        self.assertEqual(version.parse_version("2.15"), (2, 15))
        for v in ("0.1.0", "1", "x", " 0.1", "+0.1", "0.-1", "", "0.1\n", 0.1, None, 1, True):
            self.assertIsNone(version.parse_version(v), repr(v))


class CompatTests(unittest.TestCase):
    def test_current_is_0_1(self):
        self.assertEqual(SCHEMA_VERSION, "0.1")

    def test_compatible(self):
        for v in OK:
            self.assertTrue(version.is_compatible(v), v)
            self.assertEqual(version.check_schema_version(v, "x"), [], v)

    def test_incompatible(self):
        for v in BAD:
            self.assertFalse(version.is_compatible(v), repr(v))
            errs = version.check_schema_version(v, "summary")
            self.assertEqual(len(errs), 1, repr(v))
            self.assertTrue(errs[0].startswith("summary: "), errs[0])
            self.assertIn(repr(v), errs[0])  # 受け取った値
            self.assertIn("0.0-0.1", errs[0])  # 対応する範囲

    def test_other_current(self):
        self.assertTrue(version.is_compatible("1.2", current="1.3"))
        self.assertTrue(version.is_compatible("1.0", current="1.3"))
        self.assertFalse(version.is_compatible("1.4", current="1.3"))
        self.assertFalse(version.is_compatible("0.3", current="1.3"))


if __name__ == "__main__":
    unittest.main()
