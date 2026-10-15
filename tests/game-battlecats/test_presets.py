"""既定のボット(スクリプト型4種とルール型1種)の登録表のテスト(要件 11.1, 11.2、設計 Presets)。"""
import dataclasses
import json
import os
import subprocess
import sys
import unittest

import helpers  # sys.path の設定

from battlecats_bots import PRESETS, RuleBot, ScriptBot, make_preset, parse_rules_ja  # noqa: E402
from battlecats_engine import SCENARIOS, catalog, run_match  # noqa: E402

SCRIPT = helpers.ROOT / "game-battlecats" / "rules_to_json.py"
SAMPLE = helpers.ROOT / "game-battlecats" / "battlecats_bots" / "samples" / "rule_sample_ja.txt"
NAMES = ("rush", "tank", "eco", "counter", "rule_sample")
SCRIPT_NAMES = ("rush", "tank", "eco", "counter")
SEEDS = range(1, 6)
FORBIDDEN = ("insufficient_money", "spawn_cooldown")


class Waiter:
    name = "wait"

    def decide(self, obs):
        return {"action": "wait"}


def scenario(seed):
    return dataclasses.replace(SCENARIOS["basic"], seed=seed)


class TestRegistry(unittest.TestCase):
    def test_five_presets_registered(self):
        self.assertEqual(set(PRESETS), set(NAMES))
        cat = catalog()
        for name in NAMES:
            bot = make_preset(name, cat)
            self.assertTrue(callable(getattr(bot, "decide", None)), name)
            self.assertEqual(bot.name, name)
            self.assertEqual(PRESETS[name](cat).name, name)

    def test_kinds(self):
        cat = catalog()
        for name in SCRIPT_NAMES:
            self.assertIsInstance(make_preset(name, cat), ScriptBot, name)
        self.assertIsInstance(make_preset("rule_sample", cat), RuleBot)

    def test_unknown_name_lists_choices_in_japanese(self):
        with self.assertRaises(ValueError) as cm:
            make_preset("nope", catalog())
        msg = str(cm.exception)
        self.assertIn("nope", msg)
        self.assertIn("選べる", msg)
        for name in NAMES:
            self.assertIn(name, msg)

    def test_rule_sample_matches_converter_output(self):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        p = subprocess.run([sys.executable, str(SCRIPT), str(SAMPLE)], capture_output=True, env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        with open(SAMPLE, encoding="utf-8-sig") as f:
            self.assertEqual(json.loads(p.stdout.decode("utf-8")), parse_rules_ja(f.read()))

    def test_sample_is_not_placeholder(self):
        with open(SAMPLE, encoding="utf-8-sig") as f:
            self.assertNotIn("仮", f.read())


class TestNoInfeasibleActions(unittest.TestCase):
    """本物のエンジンで複数シード・両配置で回し、資金不足とクールタイム中の無効な行動が0件。"""

    def check(self, result, player, label):
        bad = [a for a in result.actions if a["player"] == player and a["reason"] in FORBIDDEN]
        self.assertEqual(bad, [], label)

    def test_presets_vs_each_other_and_wait(self):
        cat = catalog()
        for name in NAMES:
            for opp in NAMES + ("wait",):
                for seed in SEEDS:
                    for seat in (0, 1):
                        me = make_preset(name, cat)
                        other = Waiter() if opp == "wait" else make_preset(opp, cat)
                        bots = [me, other] if seat == 0 else [other, me]
                        r = run_match(bots, scenario(seed))
                        self.check(r, seat, f"{name} vs {opp} seed={seed} seat={seat}")


if __name__ == "__main__":
    unittest.main()
