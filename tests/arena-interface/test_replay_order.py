"""リプレイ(JSONL)の行の順序と重複の検証。"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import validate as v  # noqa: E402
from arena_interface.replay import build_replay, read_jsonl  # noqa: E402

SAMPLES = ROOT / "arena-interface" / "samples"

HEADER = {"type": "header", "schema_version": "0.1", "game": "battlecats", "seed": 1}
STATE = {"type": "state", "money": [0, 0], "base_hp": [10, 10], "units": []}
SPAWN = {"type": "event", "event": "spawn", "player": 0, "unit": "archer", "id": 1}
SUMMARY = {"type": "summary", "schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 5, "seed": 1,
           "action_count": 1, "invalid_actions": 0, "invalid_action_rate": 0.0, "damage_dealt": [0, 0],
           "money": [0, 0], "base_hp": [10, 10]}


def st(tick):
    return dict(STATE, tick=tick)


def ev(tick):
    return dict(SPAWN, tick=tick)


def has(errs, prefix, word):
    return any(e.startswith(prefix) and word in e for e in errs)


class OrderTests(unittest.TestCase):
    def test_valid_order(self):
        lines = [HEADER, st(0), ev(0), ev(0), st(3), ev(3), ev(5), SUMMARY]
        self.assertEqual(v.validate_replay(lines), [])
        self.assertEqual(v.validate_replay([HEADER, SUMMARY]), [])
        # 同じ tick では event のあとに state が来てもよい(減らなければ良い)
        self.assertEqual(v.validate_replay([HEADER, ev(2), st(2), SUMMARY]), [])

    def test_tick_goes_back(self):
        errs = v.validate_replay([HEADER, st(0), ev(4), ev(3), SUMMARY])
        self.assertTrue(has(errs, "line 4:", "tick"), errs)
        errs = v.validate_replay([HEADER, st(5), st(2), SUMMARY])
        self.assertTrue(has(errs, "line 3:", "tick"), errs)

    def test_double_header(self):
        errs = v.validate_replay([HEADER, st(0), HEADER, SUMMARY])
        self.assertTrue(has(errs, "line 3:", "header"), errs)
        errs = v.validate_replay([HEADER, HEADER, SUMMARY])
        self.assertTrue(has(errs, "line 2:", "header"), errs)

    def test_summary_in_middle(self):
        errs = v.validate_replay([HEADER, st(0), SUMMARY, ev(1), SUMMARY])
        self.assertTrue(has(errs, "line 3:", "summary"), errs)

    def test_double_summary(self):
        errs = v.validate_replay([HEADER, st(0), SUMMARY, SUMMARY])
        self.assertTrue(has(errs, "line 3:", "summary"), errs)

    def test_built_and_bundled_replays_valid(self):
        events = [{"tick": 2, "event": "spawn", "player": 0, "unit": "archer", "id": 1},
                  {"tick": 0, "event": "upgrade_income", "player": 1, "income": 12}]
        states = [{"tick": 2, "money": [0, 0], "base_hp": [10, 10], "units": []},
                  {"tick": 0, "money": [0, 0], "base_hp": [10, 10], "units": []}]
        sm = {k: x for k, x in SUMMARY.items() if k != "type"}
        lines = build_replay("battlecats", 1, events, states, sm)
        self.assertEqual(v.validate_replay(lines), [])
        for game in ("battlecats", "clash"):
            self.assertEqual(v.validate_replay(read_jsonl(str(SAMPLES / f"replay_{game}.jsonl"))), [], game)


if __name__ == "__main__":
    unittest.main()
