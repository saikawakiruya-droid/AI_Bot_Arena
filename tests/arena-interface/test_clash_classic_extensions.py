"""従来のクラクラ型(本物のエンジン)のための契約の追加(版 0.3)。

建物 barracks・無効理由 no_barracks / building_limit の追加で版は MINOR を上げる(0.3)。
観測の trained_units・training・map.obstacles とサマリーの buildings_destroyed は省略可能な項目で、
あるときだけ形を確かめる。追加項目が無いデータ・旧版(0.0〜0.2)のデータの検証結果は変わらない。
"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import SCHEMA_VERSION, validate as v, version  # noqa: E402

SAMPLES = ROOT / "arena-interface" / "samples"

CL_OBS = json.loads((SAMPLES / "observation_clash.json").read_text(encoding="utf-8"))
CL_SUM = {"schema_version": "0.3", "game": "clash", "winner": None, "ticks": 20, "seed": 2,
          "destruction_pct": [1, 1], "money": [100, 100], "action_count": 8, "invalid_actions": 0,
          "invalid_action_rate": 0.0, "damage_dealt": [4, 4]}


def _lines(game):
    text = (SAMPLES / f"replay_{game}.jsonl").read_text(encoding="utf-8")
    return [json.loads(s) for s in text.splitlines() if s.strip()]


def _obs(**extra):
    obs = json.loads(json.dumps(CL_OBS))
    obs.update(extra)
    return obs


class VocabularyTests(unittest.TestCase):
    def test_barracks_in_buildings(self):
        self.assertEqual(v.BUILDINGS, ("town_hall", "tower", "mine", "wall", "barracks"))
        self.assertEqual(v.BUILDABLE, ("tower", "mine", "wall", "barracks"))
        act = {"action": "build", "building": "barracks", "x": 3, "y": 4}
        self.assertEqual(v.validate_action(act, "clash"), [])
        b = {"id": 9, "type": "barracks", "x": 3, "y": 4, "hp": 120, "level": 1}
        self.assertEqual(v.validate_observation(_obs(my_buildings=CL_OBS["my_buildings"] + [b]), "clash"), [])

    def test_new_reasons_at_end(self):
        self.assertEqual(v.INVALID_REASONS[-2:], ("no_barracks", "building_limit"))
        self.assertEqual(v.INVALID_REASONS[-3], "spawn_cooldown")  # 既存の並びは変えない
        for r in ("no_barracks", "building_limit"):
            ev = {"tick": 4, "event": "invalid_action", "player": 0, "reason": r}
            self.assertEqual(v.validate_event(ev, "clash"), [])

    def test_buildings_destroyed_is_pair_int(self):
        self.assertEqual(v.SUMMARY_PAIR_INTS[-1], "buildings_destroyed")


class VersionTests(unittest.TestCase):
    def test_version_is_0_3(self):
        self.assertEqual(SCHEMA_VERSION, "0.3")

    def test_accepts_0_0_to_0_3(self):
        for ver in ("0.0", "0.1", "0.2", "0.3"):
            self.assertTrue(version.is_compatible(ver), ver)
            self.assertEqual(v.validate_summary(dict(CL_SUM, schema_version=ver), "clash"), [], ver)
        for ver in ("0.4", "1.0"):
            self.assertFalse(version.is_compatible(ver), ver)
        self.assertIn("0.0-0.3", version.check_schema_version("0.4", "x")[0])


class ObservationExtensionTests(unittest.TestCase):
    def test_trained_units(self):
        self.assertEqual(v.validate_observation(_obs(trained_units={"soldier": 2, "archer": 0}), "clash"), [])
        self.assertEqual(v.validate_observation(_obs(trained_units={}), "clash"), [])
        self.assertEqual(v.validate_trained_units({"soldier": 1}), [])
        for bad in ([], {"knight": 1}, {"soldier": -1}, {"soldier": True}, {"soldier": 1.5}, None):
            self.assertTrue(v.validate_observation(_obs(trained_units=bad), "clash"), bad)
            self.assertTrue(v.validate_trained_units(bad), bad)

    def test_training(self):
        ok = [{"unit": "soldier", "remaining": 3}, {"unit": "archer", "remaining": 0}]
        self.assertEqual(v.validate_observation(_obs(training=ok), "clash"), [])
        self.assertEqual(v.validate_observation(_obs(training=[]), "clash"), [])
        self.assertEqual(v.validate_training(ok), [])
        for bad in ({}, [{"unit": "knight", "remaining": 1}], [{"unit": "soldier", "remaining": -1}],
                    [{"unit": "soldier"}], [{"remaining": 1}], ["soldier"], [{"unit": "soldier", "remaining": False}]):
            self.assertTrue(v.validate_observation(_obs(training=bad), "clash"), bad)
            self.assertTrue(v.validate_training(bad), bad)

    def test_obstacles(self):
        obs = _obs()
        obs["map"]["obstacles"] = [[5, 3], [5, 4]]
        self.assertEqual(v.validate_observation(obs, "clash"), [])
        obs["map"]["obstacles"] = []
        self.assertEqual(v.validate_observation(obs, "clash"), [])
        self.assertEqual(v.validate_obstacles([[0, 0]]), [])
        for bad in ({}, [[1]], [[1, 2, 3]], [[1, "2"]], [(1, 2)], [[True, 2]], [5]):
            obs["map"]["obstacles"] = bad
            self.assertTrue(v.validate_observation(obs, "clash"), bad)
            self.assertTrue(v.validate_obstacles(bad), bad)

    def test_without_keys_unchanged(self):
        self.assertEqual(v.validate_observation(_obs(), "clash"), [])
        self.assertEqual(len(v.validate_observation(_obs(money="x"), "clash")), 1)


class SummaryExtensionTests(unittest.TestCase):
    def test_buildings_destroyed(self):
        self.assertEqual(v.validate_summary(dict(CL_SUM, buildings_destroyed=[3, 0]), "clash"), [])
        for bad in ([1], [1, -1], [1, 2, 3], [1.5, 0], "x", [True, 0]):
            self.assertTrue(v.validate_summary(dict(CL_SUM, buildings_destroyed=bad), "clash"), bad)

    def test_without_keys_unchanged(self):
        self.assertEqual(v.validate_summary(CL_SUM, "clash"), [])
        self.assertEqual(len(v.validate_summary(dict(CL_SUM, winner=2), "clash")), 1)

    def test_old_summaries_ignore_metrics(self):
        for ver in ("0.0", "0.1"):  # 0.1 以前は追加指標を未知の項目として無視する(従来どおり)
            self.assertEqual(v.validate_summary(dict(CL_SUM, schema_version=ver, buildings_destroyed=[1]), "clash"), [])


class OldDataTests(unittest.TestCase):
    def test_bundled_samples_still_valid(self):
        for game in ("battlecats", "clash"):
            obs = json.loads((SAMPLES / f"observation_{game}.json").read_text(encoding="utf-8"))
            self.assertEqual(v.validate_observation(obs, game), [])
            self.assertEqual(v.validate_replay(_lines(game)), [])

    def test_old_version_replays_still_valid(self):
        for ver in ("0.0", "0.1", "0.2"):
            for game in ("battlecats", "clash"):
                lines = _lines(game)
                lines[0] = dict(lines[0], schema_version=ver)
                lines[-1] = dict(lines[-1], schema_version=ver)
                self.assertEqual(v.validate_replay(lines), [], (ver, game))


if __name__ == "__main__":
    unittest.main()
