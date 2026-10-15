"""状態ログとサマリーの型の検証(v0.1 の検証の抜けの補強)。"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import validate as v  # noqa: E402

SAMPLES = ROOT / "arena-interface" / "samples"


def _lines(game):
    return [json.loads(s) for s in (SAMPLES / f"replay_{game}.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]


def _body(line):
    return {k: x for k, x in line.items() if k != "type"}


BC_STATE = {"tick": 0, "money": [1, 2], "base_hp": [3, 4],
            "units": [{"id": 1, "owner": 0, "type": "archer", "position": 12, "hp": 50}]}
CL_STATE = {"tick": 0, "money": [1, 2], "base_hp": [3, 4],
            "units": [{"id": 5, "owner": 1, "type": "soldier", "x": 3, "y": 4, "hp": 40}],
            "buildings": [{"id": 1, "owner": 0, "type": "town_hall", "x": 1, "y": 6, "hp": 300, "level": 1}]}


class StateTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(v.validate_state(BC_STATE), [])
        self.assertEqual(v.validate_state(dict(BC_STATE, tick=7, units=[dict(BC_STATE["units"][0], position=12.5)])), [])
        self.assertEqual(v.validate_state(CL_STATE, "clash"), [])

    def test_bad_tick(self):
        for tick in (-1, True, False, 1.0, 0.5, "0", None):
            self.assertTrue(v.validate_state(dict(BC_STATE, tick=tick)), repr(tick))
            self.assertTrue(v.validate_state(dict(CL_STATE, tick=tick), "clash"), repr(tick))

    def test_battlecats_unit_needs_position(self):
        u = dict(BC_STATE["units"][0])
        for bad in ({k: x for k, x in u.items() if k != "position"}, dict(u, position="3"),
                    dict(u, position=None), dict(u, position=True)):
            self.assertTrue(v.validate_state(dict(BC_STATE, units=[bad])), bad)

    def test_clash_unit_needs_int_xy(self):
        u = dict(CL_STATE["units"][0])
        for bad in ({k: x for k, x in u.items() if k != "x"}, {k: x for k, x in u.items() if k != "y"},
                    dict(u, x=1.5), dict(u, y=2.0), dict(u, x=True), dict(u, y="4")):
            self.assertTrue(v.validate_state(dict(CL_STATE, units=[bad]), "clash"), bad)

    def test_bundled_states_valid(self):
        for game in ("battlecats", "clash"):
            states = [ln for ln in _lines(game) if ln["type"] == "state"]
            self.assertTrue(states)
            for st in states:
                self.assertEqual(v.validate_state(_body(st), game), [], st)


if __name__ == "__main__":
    unittest.main()
