"""互換性の規則: 未知の項目は検証結果を変えない。既知の追加項目を含むデータは適合する。"""
import copy
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import validate as v  # noqa: E402

SAMPLES = ROOT / "arena-interface" / "samples"
UNKNOWN = {"zz_future_field": {"nested": [1, "a", None]}, "zz_flag": True}


def plus(d):
    return dict(d, **UNKNOWN)


def load(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def lines(game):
    return [json.loads(s) for s in (SAMPLES / f"replay_{game}.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]


BC_SUM = {"schema_version": "0.1", "game": "battlecats", "winner": 0, "ticks": 30, "seed": 3, "action_count": 10,
          "invalid_actions": 2, "invalid_action_rate": 0.2, "damage_dealt": [100, 20], "money": [10, 40],
          "base_hp": [500, 0]}


class UnknownFieldsTests(unittest.TestCase):
    def assertSame(self, fn, x, *args):
        self.assertEqual(fn(x, *args), fn(plus(x), *args), x)

    def test_observation(self):
        for game in ("battlecats", "clash"):
            obs = load(f"observation_{game}.json")
            self.assertEqual(v.validate_observation(plus(obs), game), [])
            # 入れ子(ユニット・建物・map)に足しても適合のまま
            deep = copy.deepcopy(obs)
            for side in ("my_units", "enemy_units", "my_buildings", "enemy_buildings"):
                if side in deep:
                    deep[side] = [plus(u) for u in deep[side]]
            if "map" in deep:
                deep["map"] = plus(deep["map"])
            self.assertEqual(v.validate_observation(plus(deep), game), [], game)
            self.assertSame(v.validate_observation, obs, game)

    def test_observation_still_rejects(self):
        bc = load("observation_battlecats.json")
        cl = load("observation_clash.json")
        unit = dict(bc["my_units"][0]) if bc["my_units"] else {"id": 1, "type": "archer", "hp": 5, "position": 3}
        unit.pop("position", None)
        cases = [
            (dict(bc, game="clash"), "battlecats"),
            (dict(bc, available_actions=["spawn", "fly"]), "battlecats"),
            (dict(bc, my_units=[unit]), "battlecats"),
            ({k: x for k, x in cl.items() if k != "map"}, "clash"),
            (dict(cl, game="battlecats"), "clash"),
            (dict(cl, available_actions=["spawn"]), "clash"),
        ]
        for obs, game in cases:
            self.assertTrue(v.validate_observation(obs, game), obs)
            self.assertTrue(v.validate_observation(plus(obs), game), obs)
            self.assertSame(v.validate_observation, obs, game)

    def test_action(self):
        for a, game in (({"action": "spawn", "unit": "archer"}, "battlecats"), ({"action": "wait"}, "battlecats"),
                        ({"action": "spawn", "unit": "dragon"}, "battlecats"), ({"action": "fly"}, "battlecats"),
                        ({"action": "build", "building": "tower", "x": 1, "y": 2}, "clash"),
                        ({"action": "deploy", "unit": "archer"}, "clash")):
            self.assertSame(v.validate_action, a, game)
        self.assertEqual(v.validate_action(plus({"action": "upgrade", "building_id": 2}), "clash"), [])

    def test_event(self):
        for e, game in (({"tick": 1, "event": "spawn", "player": 0, "unit": "archer", "id": 1}, "battlecats"),
                        ({"tick": 1, "event": "spawn", "player": 0}, "battlecats"),
                        ({"tick": 2, "event": "destroyed", "player": 1, "building": "mine", "id": 3}, "clash"),
                        ({"tick": 2, "event": "invalid_action", "player": 1, "reason": "x"}, "clash"),
                        ({"tick": 2, "event": "nope"}, "clash")):
            self.assertSame(v.validate_event, e, game)

    def test_state_and_summary(self):
        for game in ("battlecats", "clash"):
            for ln in lines(game):
                body = {k: x for k, x in ln.items() if k != "type"}
                if ln["type"] == "state":
                    self.assertEqual(v.validate_state(plus(body), game), [])
                    deep = dict(body, units=[plus(u) for u in body["units"]])
                    if "buildings" in deep:
                        deep["buildings"] = [plus(b) for b in deep["buildings"]]
                    self.assertEqual(v.validate_state(deep, game), [])
                elif ln["type"] == "summary":
                    self.assertEqual(v.validate_summary(plus(body), game), [])
        bad = {"tick": -1, "money": [1], "base_hp": [1, 1], "units": []}
        self.assertSame(v.validate_state, bad, "battlecats")
        self.assertSame(v.validate_summary, dict(BC_SUM, ticks=-1), "battlecats")
        self.assertSame(v.validate_summary, BC_SUM, "battlecats")

    def test_replay_lines(self):
        for game in ("battlecats", "clash"):
            replay = [plus(ln) for ln in lines(game)]
            self.assertEqual(v.validate_replay(replay), [], game)
        broken = [dict(lines("battlecats")[0], schema_version="2.0"), {"type": "summary"}]
        self.assertEqual(v.validate_replay(broken), v.validate_replay([plus(x) for x in broken]))

    def test_rule_bot(self):
        doc = load("rule_bot_battlecats.json")
        deep = plus(dict(doc, rules=[plus(dict(r, do=plus(r["do"]),
                                               when=r["when"] if r["when"] == "always"
                                               else plus(dict(r["when"], all=[plus(c) for c in r["when"]["all"]]))))
                                     for r in doc["rules"]]))
        self.assertEqual(v.validate_rule_bot(deep), [])
        bad = dict(doc, rules=[{"when": "always", "do": {"action": "fly"}}])
        self.assertSame(v.validate_rule_bot, bad)


class KnownExtensionsTests(unittest.TestCase):
    """既知の追加項目(契約文書の一覧にある項目)を含むデータは適合する。"""

    def test_match_end_extras(self):
        base = {"tick": 9, "event": "match_end", "winner": None, "ticks": 9}
        self.assertEqual(v.validate_event(dict(base, aborted=True, base_hp=[0, 10])), [])
        self.assertEqual(v.validate_event(dict(base, aborted=False, destruction_pct=[50, 0]), "clash"), [])

    def test_header_extras(self):
        _, game = v.validate_replay_line({"type": "header", "schema_version": "0.1", "game": "clash", "seed": 2,
                                          "scenario": "short", "map": {"width": 20, "height": 12}})
        self.assertEqual(game, "clash")
        errs, _ = v.validate_replay_line({"type": "header", "schema_version": "0.1", "game": "clash", "seed": 2,
                                          "scenario": "short", "map": {"width": 20, "height": 12}})
        self.assertEqual(errs, [])

    def test_rule_bot_extras(self):
        doc = {"schema_version": "0.1", "game": "clash", "name": "テスト用",
               "rules": [{"source": "常に待機", "when": "always", "do": {"action": "wait"}}]}
        self.assertEqual(v.validate_rule_bot(doc), [])

    def test_cause_and_operator_notes(self):
        self.assertEqual(v.validate_event({"tick": 1, "event": "spawn", "player": 0, "unit": "archer", "id": 1,
                                           "cause": {"action_seq": 0, "unit_id": 1}}), [])
        obs = load("observation_battlecats.json")
        self.assertEqual(v.validate_observation(dict(obs, operator_notes=[{"tick": 0, "text": "守れ"}])), [])

    def test_bundled_replays_contain_extras(self):
        bc, cl = lines("battlecats"), lines("clash")
        self.assertIn("scenario", cl[0])
        self.assertIn("map", cl[0])
        self.assertTrue(any(ln.get("event") == "match_end" and "base_hp" in ln for ln in bc))
        for game, ls in (("battlecats", bc), ("clash", cl)):
            self.assertEqual(v.validate_replay(ls), [], game)


if __name__ == "__main__":
    unittest.main()
