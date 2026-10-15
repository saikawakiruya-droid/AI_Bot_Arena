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


BC_SUM = {"schema_version": "0.1", "game": "battlecats", "winner": 0, "ticks": 30, "seed": 3,
          "action_count": 10, "invalid_actions": 2, "invalid_action_rate": 0.2, "damage_dealt": [100, 20],
          "money": [10, 40], "base_hp": [500, 0]}
CL_SUM = dict(BC_SUM, game="clash", destruction_pct=[12.5, 100])
del CL_SUM["base_hp"]


class SummaryTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(v.validate_summary(BC_SUM), [])
        self.assertEqual(v.validate_summary(CL_SUM, "clash"), [])
        no_actions = dict(BC_SUM, action_count=0, invalid_actions=0, invalid_action_rate=0.0, winner=None)
        self.assertEqual(v.validate_summary(no_actions), [])
        self.assertEqual(v.validate_summary(dict(BC_SUM, invalid_action_rate=1)), [])
        self.assertEqual(v.validate_summary(dict(BC_SUM, invalid_action_rate=0)), [])
        self.assertEqual(v.validate_summary(dict(BC_SUM, damage_dealt=[1.5, 0], money=[0.0, 3])), [])

    def test_bad_counts(self):
        bads = [("ticks", -1), ("ticks", 1.0), ("ticks", True), ("seed", 1.5), ("seed", True), ("seed", "1"),
                ("action_count", True), ("action_count", None), ("invalid_actions", -1), ("invalid_actions", 0.0)]
        for k, x in bads:
            self.assertTrue(v.validate_summary(dict(BC_SUM, **{k: x})), (k, x))
            self.assertTrue(v.validate_summary(dict(CL_SUM, **{k: x}), "clash"), (k, x))

    def test_negative_seed_allowed(self):
        # play-console(--seed -1)・live-arena は負のシードを受け付ける。seed は整数であればよい
        for seed in (-1, -12345, 0):
            self.assertEqual(v.validate_summary(dict(BC_SUM, seed=seed)), [], seed)
            self.assertEqual(v.validate_summary(dict(CL_SUM, seed=seed), "clash"), [], seed)

    def test_negative_seed_replay(self):
        from arena_interface.replay import build_replay
        sm = dict(BC_SUM, seed=-1)
        lines = build_replay("battlecats", -1, [], [{"tick": 0, "money": [0, 0], "base_hp": [1, 1], "units": []}], sm)
        self.assertEqual(v.validate_replay(lines), [])

    def test_bad_rate(self):
        for x in (1.5, -0.1, "0.1", None, True, [0.1]):
            self.assertTrue(v.validate_summary(dict(BC_SUM, invalid_action_rate=x)), repr(x))

    def test_bad_pairs(self):
        for k in ("damage_dealt", "money"):
            for x in ([1, 2, 3], [1, "2"], [1], "12", None, [True, 0], {"0": 1, "1": 2}):
                self.assertTrue(v.validate_summary(dict(BC_SUM, **{k: x})), (k, x))
                self.assertTrue(v.validate_summary(dict(CL_SUM, **{k: x}), "clash"), (k, x))
        for x in ([1], [1, 2, 3], [1, "x"], 5):
            self.assertTrue(v.validate_summary(dict(BC_SUM, base_hp=x)), ("base_hp", x))
            self.assertTrue(v.validate_summary(dict(CL_SUM, destruction_pct=x), "clash"), ("destruction_pct", x))

    def test_optional_metrics_not_required(self):
        # 資源利用効率・ユニットごとの戦績は必須にしない(あっても拒否しない)
        self.assertEqual(v.validate_summary(dict(BC_SUM, resource_efficiency=[0.5, 0.7],
                                                 unit_stats={"archer": {"spawned": 3}})), [])

    def test_bundled_summaries_valid(self):
        for game in ("battlecats", "clash"):
            sm = _lines(game)[-1]
            self.assertEqual(sm["type"], "summary")
            self.assertEqual(v.validate_summary(_body(sm), game), [], game)


if __name__ == "__main__":
    unittest.main()
