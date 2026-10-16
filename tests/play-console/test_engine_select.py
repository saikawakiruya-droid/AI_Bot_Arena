"""エンジンの選択(--engine mock|real)と、本物のエンジン向けの文言(game-battlecats 13.1, 13.3〜13.6)。"""
import io
import os
import re
import tempfile
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import cli
from play_console.console_io import Screen
from play_console.games import ENGINES, GAMES, get_game
from play_console.messages import REASON_TEXT, describe_invalid, help_text
from play_console.render import render_status
from play_console.session import SessionConfig, make_input, run_session

import battlecats_engine
import battlecats_mock
from battlecats_bots import PRESETS, make_preset
from arena_interface.replay import read_jsonl
from arena_interface.validate import validate_replay

REAL_RULE = "射程内の敵ユニットを攻撃し、敵がいなければ前進、相手の基地が射程に入れば基地を攻撃(攻撃間隔はユニットごと)"


def _play(argv_tail, game="battlecats", script=None):
    """疑似プレイを1回行い、(終了コード, 画面出力, stderr) を返す。"""
    out, err = io.StringIO(), io.StringIO()
    argv = [game, *argv_tail]
    tmp = None
    if script is not None:
        tmp = tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False)
        tmp.write("\n".join(script) + "\n")
        tmp.close()
        argv += ["--script", tmp.name]
    try:
        code = cli.main(argv, stdout=out, stderr=err)
    finally:
        if tmp is not None:
            os.unlink(tmp.name)
    return code, out.getvalue(), err.getvalue()


class EngineRegistryTests(unittest.TestCase):
    def test_engines_per_game(self):
        self.assertEqual(ENGINES, {"battlecats": ("mock", "real"), "clash": ("mock", "real")})

    def test_default_is_mock_registry(self):
        for name in GAMES:
            self.assertIs(get_game(name), GAMES[name])
            self.assertIs(get_game(name, "mock"), GAMES[name])
            self.assertEqual(GAMES[name].engine, "mock")
        self.assertIs(GAMES["battlecats"].run_match, battlecats_mock.run_match)

    def test_real_battlecats_uses_real_engine(self):
        g = get_game("battlecats", "real")
        self.assertEqual((g.name, g.title, g.engine), ("battlecats", "にゃんこ型", "real"))
        self.assertIs(g.run_match, battlecats_engine.run_match)
        self.assertIs(g.scenarios, battlecats_engine.SCENARIOS)
        sc = g.make_scenario("basic")
        self.assertEqual(g.catalog(sc), battlecats_engine.catalog(sc))
        self.assertEqual(g.default_scenario, "basic")
        self.assertEqual(g.default_opponent, "counter")

    def test_real_policies_include_mock_policies_and_presets(self):
        g = get_game("battlecats", "real")
        self.assertEqual(list(g.policies), ["threshold", "random", "spawn", "wait", *PRESETS])
        sc = g.make_scenario("basic")
        cat = battlecats_engine.catalog(sc)
        obs = {"player": 0, "money": 500, "income": 10, "my_units": [], "enemy_units": [
            {"id": 9, "type": "archer", "hp": 70, "position": 30}],
            "spawn_cooldowns": {"swordsman": 0, "shield": 0, "archer": 0},
            "available_actions": ["spawn", "upgrade_income", "wait"]}
        for name in PRESETS:
            self.assertEqual(g.make_policy(name, sc, 1)(dict(obs)), make_preset(name, cat).decide(dict(obs)), name)

    def test_clash_real_can_be_chosen_and_unknown_engine_is_rejected(self):
        self.assertEqual(get_game("clash", "real").engine, "real")
        with self.assertRaises(ValueError) as cm:
            get_game("clash", "fast")
        self.assertEqual(str(cm.exception), "エンジン「fast」は クラクラ型 にはありません。選べる値: mock, real")
        with self.assertRaises(ValueError) as cm:
            get_game("battlecats", "fast")
        self.assertIn("選べる値: mock, real", str(cm.exception))


class CliEngineTests(unittest.TestCase):
    def test_engine_option_defaults_to_mock(self):
        cfg, *_ = cli.parse_config(["battlecats"])
        self.assertEqual(cfg.engine, "mock")
        cfg, *_ = cli.parse_config(["battlecats", "--engine", "real", "--opponent", "counter"])
        self.assertEqual((cfg.engine, cfg.opponent), ("real", "counter"))

    def test_clash_real_can_be_chosen(self):
        cfg, *_ = cli.parse_config(["clash", "--engine", "real", "--autopilot", "wait"])
        self.assertEqual((cfg.game, cfg.engine), ("clash", "real"))

    def test_preset_names_only_with_real(self):
        code, _, err = _play(["--opponent", "counter", "--autopilot", "wait"])
        self.assertEqual(code, 2)
        self.assertIn("方針「counter」はありません", err)
        cfg, *_ = cli.parse_config(["battlecats", "--engine", "real", "--autopilot", "rule_sample"])
        self.assertEqual(cfg.engine, "real")

    def test_mock_output_unchanged_by_explicit_mock(self):
        args = ["--max-ticks", "60", "--autopilot", "threshold"]
        self.assertEqual(_play(args), _play(["--engine", "mock", *args]))


class RealMatchTests(unittest.TestCase):
    def test_real_match_runs_and_replay_is_valid(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "real.jsonl")
            code, out, err = _play(["--engine", "real", "--max-ticks", "120", "--autopilot", "eco",
                                    "--replay", path])
            self.assertEqual(code, 0, err)
            lines = read_jsonl(path)
            self.assertEqual(validate_replay(lines), [])
        self.assertIn("エンジン: 本物(real)", out)
        self.assertIn("相手の方針: counter", out)
        self.assertIn("最大tick: 120", out)
        self.assertIn("[試合結果]", out)

    def test_real_match_matches_engine_run_match(self):
        cfg = SessionConfig(game="battlecats", engine="real", max_ticks=80, opponent="tank", interactive=False)
        inp = make_input(cfg, autopilot="rush")
        out = io.StringIO()
        self.assertEqual(run_session(cfg, inp, Screen(out)), 0)
        sc = battlecats_engine.SCENARIOS["basic"]
        import dataclasses
        sc = dataclasses.replace(sc, max_ticks=80)
        cat = battlecats_engine.catalog(sc)
        result = battlecats_engine.run_match([make_preset("rush", cat), make_preset("tank", cat)], sc)
        w = result.summary["winner"]
        verdict = "引き分け" if w is None else ("あなたの勝ち" if w == 0 else "あなたの負け")
        self.assertIn(f"結果: {verdict}(終了 tick {result.summary['ticks']})", out.getvalue())
        bh = result.summary["base_hp"]
        self.assertIn(f"基地HP: あなた {bh[0]} / 相手 {bh[1]}", out.getvalue())

    def test_cooldown_reason_shown_with_remaining_ticks(self):
        code, out, err = _play(["--engine", "real", "--max-ticks", "30", "--opponent", "wait"],
                               script=["spawn swordsman", "spawn swordsman"])
        self.assertEqual(code, 0, err)
        self.assertRegex(out, r"召喚できませんでした: 召喚の待ち時間\(クールタイム\)中です\(あと \d+ tick\)")
        self.assertRegex(out, r"召喚待ち 剣士あと\d+tick")

    def test_mock_transcript_has_no_engine_line(self):
        _, out, _ = _play(["--max-ticks", "20", "--autopilot", "wait"])
        self.assertNotIn("エンジン:", out)


class RealTextTests(unittest.TestCase):
    def setUp(self):
        self.real_cat = battlecats_engine.catalog(battlecats_engine.SCENARIOS["basic"])
        self.mock_cat = battlecats_mock.catalog(battlecats_mock.SCENARIOS["basic"])

    def test_real_help_describes_real_rules(self):
        text = help_text("battlecats", self.real_cat)
        self.assertIn(REAL_RULE, text)
        self.assertIn(f"{REASON_TEXT['spawn_cooldown']}: ", text)
        self.assertIn("射程7", text)
        self.assertIn("攻撃間隔3", text)
        self.assertIn("召喚の待ち時間25tick", text)
        self.assertNotIn("ユニット同士は戦いません", text)
        self.assertNotIn("None", text)

    def test_mock_help_keeps_old_rules(self):
        text = help_text("battlecats", self.mock_cat)
        self.assertIn("ユニット同士は戦いません", text)
        self.assertIn(f"着いたら {self.mock_cat['base_attack_every']}tickごとに基地を攻撃します", text)
        self.assertNotIn(REAL_RULE, text)
        self.assertNotIn(REASON_TEXT["spawn_cooldown"], text)

    def test_cooldown_reason_detail(self):
        obs = {"player": 0, "spawn_cooldowns": {"swordsman": 4, "shield": 0, "archer": 0}}
        text = describe_invalid("battlecats", "spawn_cooldown", {"action": "spawn", "unit": "swordsman"},
                                obs, self.real_cat, 100)
        self.assertEqual(text, "召喚できませんでした: 召喚の待ち時間(クールタイム)中です(あと 4 tick)")

    def test_status_shows_cooldowns_only_when_observed(self):
        base = {"money": 100, "income": 10, "my_base_hp": 1000, "enemy_base_hp": 1000}
        mock_line = render_status("battlecats", base, self.mock_cat, 0)
        self.assertNotIn("召喚待ち", mock_line)
        idle = render_status("battlecats", {**base, "spawn_cooldowns": {"swordsman": 0, "shield": 0, "archer": 0}},
                             self.real_cat, 0)
        self.assertEqual(idle, mock_line)
        busy = render_status("battlecats", {**base, "spawn_cooldowns": {"swordsman": 5, "shield": 0, "archer": 12}},
                             self.real_cat, 0)
        self.assertTrue(busy.startswith(mock_line))
        self.assertIn("召喚待ち 剣士あと5tick 弓兵あと12tick", busy)
        self.assertTrue(re.fullmatch(r".*召喚待ち 剣士あと5tick 弓兵あと12tick", busy))


if __name__ == "__main__":
    unittest.main()
