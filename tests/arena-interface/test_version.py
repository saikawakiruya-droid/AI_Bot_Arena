"""版の解析と互換判定(arena_interface.version)と、header・summary・ルールボット定義への適用。"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import SCHEMA_VERSION  # noqa: E402
from arena_interface import version  # noqa: E402

OK = ("0.3", "0.2", "0.1", "0.0")
BAD = ("0.4", "1.0", "0.1.0", "00.1", "0.01", "01.0", "1", "x", " 0.1", "0.1 ", "+0.1", "0.-1", "", 0.1, None, 1, True, ["0", "1"])


class ParseTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(version.parse_version("0.1"), (0, 1))
        self.assertEqual(version.parse_version("2.15"), (2, 15))
        self.assertEqual(version.parse_version("10.20"), (10, 20))
        for v in ("00.1", "0.01", "01.1", "0.00", "0.1.0", "1", "x", " 0.1", "+0.1", "0.-1", "", "0.1\n", 0.1, None, 1, True):
            self.assertIsNone(version.parse_version(v), repr(v))


class CompatTests(unittest.TestCase):
    def test_current_is_0_3(self):
        # 0.2: 無効理由 spawn_cooldown・終わり方 END_REASONS の列挙値の追加(MINOR を上げる)
        # 0.3: 建物 barracks・無効理由 no_barracks / building_limit の列挙値の追加(MINOR を上げる)
        self.assertEqual(SCHEMA_VERSION, "0.3")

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
            self.assertIn("0.0-0.3", errs[0])  # 対応する範囲

    def test_other_current(self):
        self.assertTrue(version.is_compatible("1.2", current="1.3"))
        self.assertTrue(version.is_compatible("1.0", current="1.3"))
        self.assertFalse(version.is_compatible("1.4", current="1.3"))
        self.assertFalse(version.is_compatible("0.3", current="1.3"))


SAMPLES = ROOT / "arena-interface" / "samples"


def _replay(game):
    return [json.loads(s) for s in (SAMPLES / f"replay_{game}.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]


class AppliedTests(unittest.TestCase):
    """header・summary・ルールボット定義の3か所で同じ判定になる。"""

    BAD3 = ("0.4", "1.0", "0.1.0", "x", None)

    def test_header(self):
        from arena_interface.validate import validate_replay_line
        base = {"type": "header", "game": "battlecats", "seed": 1}
        for ok in OK:
            self.assertEqual(validate_replay_line(dict(base, schema_version=ok))[0], [], ok)
        for bad in self.BAD3:
            errs, _ = validate_replay_line(dict(base, schema_version=bad))
            self.assertEqual(errs, version.check_schema_version(bad, "replay header"), repr(bad))

    def test_summary(self):
        from arena_interface.validate import validate_summary
        sm = dict(_replay("battlecats")[-1])
        sm.pop("type")
        for ok in OK:
            self.assertEqual(validate_summary(dict(sm, schema_version=ok)), [], ok)
        for bad in self.BAD3:
            errs = validate_summary(dict(sm, schema_version=bad))
            self.assertEqual(errs, version.check_schema_version(bad, "summary"), repr(bad))

    def test_rule_bot(self):
        from arena_interface.validate import validate_rule_bot
        doc = json.loads((SAMPLES / "rule_bot_battlecats.json").read_text(encoding="utf-8"))
        for ok in OK:
            self.assertEqual(validate_rule_bot(dict(doc, schema_version=ok)), [], ok)
        for bad in self.BAD3:
            errs = validate_rule_bot(dict(doc, schema_version=bad))
            self.assertEqual(errs, version.check_schema_version(bad, "rule bot"), repr(bad))

    def test_replay_with_bad_versions(self):
        from arena_interface.validate import validate_replay
        lines = _replay("clash")
        self.assertEqual(validate_replay(lines), [])
        lines[0] = dict(lines[0], schema_version="1.0")
        lines[-1] = dict(lines[-1], schema_version="0.4")
        errs = validate_replay(lines)
        self.assertTrue(any(e.startswith("line 1: replay header: schema_version '1.0'") for e in errs), errs)
        self.assertTrue(any(e.startswith(f"line {len(lines)}: summary: schema_version '0.4'") for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
