"""契約文書(arena-interface/CONTRACT.md)と検証の定義(定数カタログ・版・追加項目)の食い違いを検出する。

文書では値をバッククォートで囲んだ識別子(例: `spawn`)として書く。このテストはその表記を探す。
"""
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import SCHEMA_VERSION  # noqa: E402
from arena_interface import validate as v  # noqa: E402
from arena_interface.http_client import MAX_BODY  # noqa: E402

DOC = ROOT / "arena-interface" / "CONTRACT.md"

# 既知の省略可能な追加項目(Requirement 9.5)
EXTENSIONS = ("cause", "action_seq", "unit_id", "building_id", "operator_notes", "aborted", "base_hp",
              "destruction_pct", "scenario", "map", "name", "source", "spawn_cooldowns",
              "resource_efficiency", "invalid_reasons", "unit_stats", "end_reason",
              "trained_units", "training", "obstacles", "buildings_destroyed")


def text():
    return DOC.read_text(encoding="utf-8")


def idents(s):
    return set(re.findall(r"`([^`\n]+)`", s))


class ContractDocTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(DOC.is_file(), "arena-interface/CONTRACT.md が無い")
        self.doc = text()
        self.ids = idents(self.doc)

    def assertIdents(self, values, what):
        missing = [x for x in values if str(x) not in self.ids]
        self.assertEqual(missing, [], f"{what} が契約文書に `...` で載っていない")

    def test_catalog(self):
        self.assertIdents(v.GAMES, "GAMES")
        for game in v.GAMES:
            self.assertIdents(v.UNITS[game], f"UNITS[{game}]")
            self.assertIdents(v.ACTIONS[game], f"ACTIONS[{game}]")
            self.assertIdents(v.EVENTS[game], f"EVENTS[{game}]")
        self.assertIdents(v.BUILDINGS, "BUILDINGS")
        self.assertIdents(v.BUILDABLE, "BUILDABLE")
        self.assertIdents(v.INVALID_REASONS, "INVALID_REASONS")
        self.assertIdents(v.COMMON_EVENTS, "COMMON_EVENTS")
        self.assertIdents(v.RULE_VARS, "RULE_VARS")
        self.assertIdents(v.RULE_OPS, "RULE_OPS")
        self.assertIdents(v.END_REASONS, "END_REASONS")
        self.assertIdents(v.SUMMARY_PAIR_INTS, "SUMMARY_PAIR_INTS")
        self.assertIdents(v.UNIT_STAT_KEYS, "UNIT_STAT_KEYS")

    def test_event_required_fields_on_one_row(self):
        """各イベントの種類と必須項目が、同じ行(表の1行)に揃って載っている。"""
        rows = [idents(line) for line in self.doc.splitlines()]
        tables = [(f"EVENTS[{g}]", v.EVENTS[g]) for g in v.GAMES] + [("COMMON_EVENTS", v.COMMON_EVENTS)]
        for what, table in tables:
            for kind, fields in table.items():
                ok = any(kind in r and set(fields) <= r for r in rows)
                self.assertTrue(ok, f"{what}: `{kind}` と必須項目 {fields} が同じ行に無い")

    def test_version_and_limits(self):
        self.assertIdents((SCHEMA_VERSION, "schema_version", "MAJOR.MINOR"), "版")
        self.assertIdents((str(MAX_BODY), "POST /decide"), "HTTP")

    def test_extensions_listed(self):
        self.assertIdents(EXTENSIONS, "既知の追加項目")

    def test_detects_missing_constant(self):
        """文書から定数を1つ消すと食い違いとして検出できる(検出の仕組み自体の確認)。"""
        removed = self.doc.replace("`income_cap`", "income_cap")
        self.assertNotIn("income_cap", idents(removed))


if __name__ == "__main__":
    unittest.main()
