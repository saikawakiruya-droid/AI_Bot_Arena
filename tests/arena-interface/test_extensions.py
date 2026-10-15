"""契約の省略可能な追加項目(イベントの cause・観測の operator_notes)の検証。"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import SCHEMA_VERSION, validate as v  # noqa: E402

SAMPLES = ROOT / "arena-interface" / "samples"

BC_OBS = {"game": "battlecats", "tick": 0, "player": 0, "money": 150, "income": 10, "my_base_hp": 1000,
          "enemy_base_hp": 1000, "my_units": [], "enemy_units": [],
          "available_actions": ["spawn", "upgrade_income", "wait"]}
SPAWN = {"tick": 3, "event": "spawn", "player": 0, "unit": "archer", "id": 4}
CLASH_HIT = {"tick": 9, "event": "hit", "player": 1, "target_player": 0, "damage": 5, "target_id": 2}


class CauseTests(unittest.TestCase):
    def test_valid_shapes(self):
        for c in ({"action_seq": 0}, {"action_seq": 12, "unit_id": 4}, {"action_seq": None},
                  {"action_seq": 3, "building_id": 7}, {"action_seq": 1, "unit_id": 2, "building_id": 3}):
            self.assertEqual(v.validate_cause(c), [], c)

    def test_invalid_shapes(self):
        for c in ("x", None, [], {}, {"unit_id": 1}, {"action_seq": -1}, {"action_seq": 1.0},
                  {"action_seq": True}, {"action_seq": "0"}, {"action_seq": 0, "unit_id": "4"},
                  {"action_seq": 0, "unit_id": None}, {"action_seq": 0, "building_id": 1.5},
                  {"action_seq": 0, "building_id": False}):
            self.assertTrue(v.validate_cause(c), c)

    def test_event_with_cause(self):
        self.assertEqual(v.validate_event(dict(SPAWN, cause={"action_seq": 0, "unit_id": 4})), [])
        self.assertEqual(v.validate_event(dict(CLASH_HIT, cause={"action_seq": None}), "clash"), [])
        self.assertEqual(v.validate_event({"tick": 5, "event": "match_end", "winner": 0, "ticks": 5,
                                           "cause": {"action_seq": None}}), [])
        self.assertTrue(v.validate_event(dict(SPAWN, cause={"action_seq": -2})))
        self.assertTrue(v.validate_event(dict(SPAWN, cause="spawn")))

    def test_event_without_cause_unchanged(self):
        self.assertEqual(v.validate_event(SPAWN), [])
        bad = {"tick": 3, "event": "spawn", "player": 0}
        self.assertEqual(v.validate_event(bad), v.validate_event(dict(bad, cause={"action_seq": 0})))

    def test_replay_line_with_cause(self):
        _, game = v.validate_replay_line({"type": "header", "schema_version": SCHEMA_VERSION,
                                          "game": "battlecats", "seed": 1})
        errs, _ = v.validate_replay_line(dict(SPAWN, type="event", cause={"action_seq": 0}), game)
        self.assertEqual(errs, [])
        errs, _ = v.validate_replay_line(dict(SPAWN, type="event", cause={}), game)
        self.assertTrue(errs)


class OperatorNotesTests(unittest.TestCase):
    def test_valid(self):
        for notes in ([], [{"tick": 0, "text": "a"}], [{"tick": 30, "text": "x" * 1000}, {"tick": 31, "text": "守れ"}]):
            self.assertEqual(v.validate_observation(dict(BC_OBS, operator_notes=notes)), [], notes)

    def test_invalid(self):
        for notes in ("memo", None, {"tick": 0, "text": "a"}, ["a"], [{"tick": 0}], [{"text": "a"}],
                      [{"tick": -1, "text": "a"}], [{"tick": True, "text": "a"}], [{"tick": 1.0, "text": "a"}],
                      [{"tick": 0, "text": ""}], [{"tick": 0, "text": "x" * 1001}], [{"tick": 0, "text": 3}]):
            self.assertTrue(v.validate_observation(dict(BC_OBS, operator_notes=notes)), notes)

    def test_clash_observation_with_notes(self):
        obs = json.loads((SAMPLES / "observation_clash.json").read_text(encoding="utf-8"))
        self.assertEqual(v.validate_observation(dict(obs, operator_notes=[{"tick": 1, "text": "壁を建てて"}]), "clash"), [])
        self.assertTrue(v.validate_observation(dict(obs, operator_notes=[{"tick": 1, "text": ""}]), "clash"))

    def test_without_notes_unchanged(self):
        self.assertEqual(v.validate_observation(BC_OBS), [])
        bad = dict(BC_OBS, player=2)
        self.assertEqual(v.validate_observation(bad), v.validate_observation(dict(bad, operator_notes=[])))


class BackwardCompatTests(unittest.TestCase):
    def test_schema_version_unchanged(self):
        self.assertEqual(SCHEMA_VERSION, json.loads(
            (SAMPLES / "replay_battlecats.jsonl").read_text(encoding="utf-8").splitlines()[0])["schema_version"])

    def test_bundled_samples_still_valid(self):
        for game in ("battlecats", "clash"):
            obs = json.loads((SAMPLES / f"observation_{game}.json").read_text(encoding="utf-8"))
            self.assertEqual(v.validate_observation(obs, game), [])
            lines = [json.loads(s) for s in (SAMPLES / f"replay_{game}.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]
            self.assertEqual(v.validate_replay(lines), [])


if __name__ == "__main__":
    unittest.main()
