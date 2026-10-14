import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import validate as v  # noqa: E402

BC_OBS = {"game": "battlecats", "tick": 0, "player": 0, "money": 150, "income": 10, "my_base_hp": 1000,
          "enemy_base_hp": 1000, "my_units": [{"id": 1, "type": "swordsman", "position": 35, "hp": 90}],
          "enemy_units": [], "available_actions": ["spawn", "upgrade_income", "wait"]}


class ObservationTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(v.validate_observation(BC_OBS), [])

    def test_missing_and_bad_fields(self):
        self.assertTrue(v.validate_observation({}))
        bad = dict(BC_OBS, player=2)
        self.assertTrue(v.validate_observation(bad))
        bad = dict(BC_OBS, my_units=[{"id": 1, "type": "dragon", "position": 1, "hp": 1}])
        self.assertTrue(v.validate_observation(bad))
        bad = dict(BC_OBS, money=True)  # bool は int として扱わない
        self.assertTrue(v.validate_observation(bad))

    def test_wrong_game(self):
        self.assertTrue(v.validate_observation(dict(BC_OBS, game="clash"), "battlecats"))


class ActionTests(unittest.TestCase):
    def test_battlecats(self):
        self.assertEqual(v.validate_action({"action": "spawn", "unit": "archer"}), [])
        self.assertEqual(v.validate_action({"action": "wait"}), [])
        self.assertTrue(v.validate_action({"action": "spawn", "unit": "dragon"}))
        self.assertTrue(v.validate_action({"action": "fly"}))
        self.assertTrue(v.validate_action("wait"))

    def test_clash(self):
        ok = [{"action": "build", "building": "tower", "x": 3, "y": 4}, {"action": "upgrade", "building_id": 2},
              {"action": "train", "unit": "soldier"}, {"action": "deploy", "unit": "archer", "x": 1, "y": 1},
              {"action": "wait"}]
        for a in ok:
            self.assertEqual(v.validate_action(a, "clash"), [], a)
        for a in ({"action": "build", "building": "town_hall", "x": 1, "y": 1}, {"action": "build", "building": "tower"},
                  {"action": "deploy", "unit": "soldier"}, {"action": "spawn", "unit": "archer"}):
            self.assertTrue(v.validate_action(a, "clash"), a)


class EventStateSummaryTests(unittest.TestCase):
    def test_events(self):
        self.assertEqual(v.validate_event({"tick": 1, "event": "spawn", "player": 0, "unit": "archer", "id": 1}), [])
        self.assertTrue(v.validate_event({"tick": 1, "event": "spawn", "player": 0}))
        self.assertTrue(v.validate_event({"tick": 1, "event": "nope"}))
        self.assertTrue(v.validate_event({"tick": 1, "event": "invalid_action", "player": 0, "reason": "because"}))
        self.assertEqual(v.validate_event({"tick": 1, "event": "invalid_action", "player": 0,
                                           "reason": "insufficient_money"}), [])

    def test_state(self):
        st = {"tick": 0, "money": [1, 2], "base_hp": [3, 4], "units": []}
        self.assertEqual(v.validate_state(st), [])
        self.assertTrue(v.validate_state(dict(st, money=[1])))
        self.assertTrue(v.validate_state(st, "clash"))  # buildings が無い

    def test_summary(self):
        sm = {"schema_version": "0.1", "game": "battlecats", "winner": None, "ticks": 1, "seed": 1,
              "action_count": 0, "invalid_actions": 0, "invalid_action_rate": 0.0, "damage_dealt": [0, 0],
              "money": [0, 0], "base_hp": [1, 1]}
        self.assertEqual(v.validate_summary(sm), [])
        self.assertTrue(v.validate_summary(dict(sm, winner=5)))


class RuleBotTests(unittest.TestCase):
    def test_sample_rule_bot(self):
        doc = json.loads((ROOT / "arena-interface" / "samples" / "rule_bot_battlecats.json").read_text(encoding="utf-8"))
        self.assertEqual(v.validate_rule_bot(doc), [])

    def test_rejects_undefined(self):
        base = {"schema_version": "0.1", "game": "battlecats"}
        bad_var = dict(base, rules=[{"when": {"all": [{"var": "weather", "op": ">=", "value": 1}]},
                                     "do": {"action": "wait"}}])
        bad_op = dict(base, rules=[{"when": {"all": [{"var": "money", "op": "~", "value": 1}]},
                                    "do": {"action": "wait"}}])
        bad_do = dict(base, rules=[{"when": "always", "do": {"action": "spawn", "unit": "dragon"}}])
        for doc in (bad_var, bad_op, bad_do):
            self.assertTrue(v.validate_rule_bot(doc), doc)


class SampleTests(unittest.TestCase):
    def test_all_samples_valid(self):
        from arena_interface.replay import read_jsonl
        d = ROOT / "arena-interface" / "samples"
        for game in ("battlecats", "clash"):
            self.assertEqual(v.validate_replay(read_jsonl(str(d / f"replay_{game}.jsonl"))), [], game)
            obs = json.loads((d / f"observation_{game}.json").read_text(encoding="utf-8"))
            self.assertEqual(v.validate_observation(obs, game), [], game)

    def test_replay_rejects_broken(self):
        self.assertTrue(v.validate_replay([]))
        self.assertTrue(v.validate_replay([{"type": "event", "tick": 0, "event": "wait"}]))


if __name__ == "__main__":
    unittest.main()
