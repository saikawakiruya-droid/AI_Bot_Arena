"""サンプル置き場(arena-interface/samples/)の追加サンプル(ルールボット・行動)の適合。"""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

from arena_interface import validate as v  # noqa: E402

SAMPLES = ROOT / "arena-interface" / "samples"


def load(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


class ActionSampleTests(unittest.TestCase):
    def test_actions_valid_and_cover_all(self):
        for game in v.GAMES:
            actions = load(f"actions_{game}.json")
            self.assertIsInstance(actions, list)
            for a in actions:
                self.assertEqual(v.validate_action(a, game), [], (game, a))
            self.assertEqual({a["action"] for a in actions}, set(v.ACTIONS[game]), game)


class RuleBotSampleTests(unittest.TestCase):
    def test_clash_rule_bot(self):
        doc = load("rule_bot_clash.json")
        self.assertEqual(doc["game"], "clash")
        self.assertEqual(v.validate_rule_bot(doc), [])
        used = {r["do"]["action"] for r in doc["rules"]}
        self.assertTrue({"build", "train", "deploy", "wait"} <= used, used)
        for r in doc["rules"]:
            self.assertIsInstance(r.get("source"), str, r)
            self.assertTrue(r["source"])

    def test_all_rule_bots_valid(self):
        for game in v.GAMES:
            self.assertEqual(v.validate_rule_bot(load(f"rule_bot_{game}.json")), [], game)


if __name__ == "__main__":
    unittest.main()
