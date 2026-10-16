"""既定のボット(スクリプト型4種とルール型1種)の登録表のテスト(要件 15.1, 15.2、設計 Presets)。

各既定ボットを本物のエンジンで全シナリオ・複数シード・両配置で回し、15.2 の理由の無効な行動が
0件であることを確かめる(ボットの実行可否の判定とエンジンの判定の一致の確認を兼ねる)。
"""
import dataclasses
import json
import os
import subprocess
import sys
import unittest

import helpers  # sys.path の設定

from clash_bots import PRESETS, RuleBot, ScriptBot, make_preset, parse_rules_ja  # noqa: E402
from clash_engine import SCENARIOS, catalog, run_match  # noqa: E402

SCRIPT = helpers.ROOT / "game-clash" / "rules_to_json.py"
SAMPLE = helpers.ROOT / "game-clash" / "clash_bots" / "samples" / "rule_sample_ja.txt"
NAMES = ("rush", "turtle", "eco", "balanced", "rule_sample")
SCRIPT_NAMES = ("rush", "turtle", "eco", "balanced")
SEEDS = range(1, 3)
# 15.2 の理由(資金不足・範囲外・使用中・建物数の上限・兵舎が無い・ユニット数の上限・訓練済みのユニットが無い)
FORBIDDEN = ("insufficient_money", "out_of_bounds", "occupied", "building_limit", "no_barracks", "unit_limit",
             "no_trained_unit")


class Waiter:
    name = "wait"

    def decide(self, obs):
        return {"action": "wait"}


def scenario(name, seed):
    return dataclasses.replace(SCENARIOS[name], seed=seed)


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

    def test_presets_are_deterministic(self):
        """乱数を使わない: 同じ組・同じシードの試合は同じ結果になる。"""
        cat = catalog()
        for name in NAMES:
            a = run_match([make_preset(name, cat), make_preset("balanced", cat)], scenario("basic", 3))
            b = run_match([make_preset(name, cat), make_preset("balanced", cat)], scenario("basic", 3))
            self.assertEqual(helpers.fingerprint(a), helpers.fingerprint(b), name)


class TestNoInfeasibleActions(unittest.TestCase):
    """本物のエンジンで全シナリオ・複数シード・両配置で回し、15.2 の理由の無効な行動が0件。"""

    def check(self, result, player, label):
        bad = [(a["tick"], a["action"], a["reason"]) for a in result.actions
               if a["player"] == player and a["reason"] in FORBIDDEN]
        self.assertEqual(bad, [], label)

    def run_all(self, catalog_of, scenarios, seeds):
        for sc_name in scenarios:
            cat = catalog_of(sc_name)
            for name in NAMES:
                for opp in NAMES + ("wait",):
                    for seed in seeds:
                        for seat in (0, 1):
                            me = make_preset(name, cat)
                            other = Waiter() if opp == "wait" else make_preset(opp, cat)
                            bots = [me, other] if seat == 0 else [other, me]
                            r = run_match(bots, scenario(sc_name, seed))
                            self.check(r, seat, f"{sc_name}: {name} 対 {opp} seed={seed} seat={seat}")

    def test_presets_with_scenario_catalog(self):
        self.run_all(catalog, SCENARIOS, SEEDS)

    def test_presets_with_basic_catalog_on_every_scenario(self):
        """盤面の大きさは観測から読む: 基本シナリオのカタログで作ったボットも、どのシナリオでも無効な行動を出さない。"""
        self.run_all(lambda _name: catalog("basic"), [n for n in SCENARIOS if n != "basic"], range(1, 2))

    def test_presets_act_on_wide_scenario(self):
        """観測の盤面の大きさで座標を計算するので、広いシナリオでも両配置で建設・出撃する。"""
        for name in SCRIPT_NAMES:
            for seat in (0, 1):
                cat = catalog("basic")
                bots = [make_preset(name, cat), Waiter()] if seat == 0 else [Waiter(), make_preset(name, cat)]
                r = run_match(bots, scenario("wide", 1))
                kinds = {a["action"]["action"] for a in r.actions if a["player"] == seat and a["valid"]}
                self.assertIn("build", kinds, f"{name} seat={seat}")
                self.assertIn("deploy", kinds, f"{name} seat={seat}")


    def test_rule_sample_acts_on_wide_scenario_in_both_seats(self):
        """基本シナリオのカタログで作った rule_sample も、広いシナリオの両配置で建設・訓練・出撃する。"""
        for seat in (0, 1):
            cat = catalog("basic")
            bots = ([make_preset("rule_sample", cat), Waiter()] if seat == 0
                    else [Waiter(), make_preset("rule_sample", cat)])
            r = run_match(bots, scenario("wide", 1))
            kinds = {a["action"]["action"] for a in r.actions if a["player"] == seat and a["valid"]}
            self.assertTrue({"build", "train", "deploy"} <= kinds, f"seat={seat}: {kinds}")
            self.assertEqual(r.summary["winner"], seat, f"seat={seat}")

if __name__ == "__main__":
    unittest.main()
