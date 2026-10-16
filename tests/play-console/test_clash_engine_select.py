"""クラクラ型の本物のエンジンの選択(--engine real)と、本物の値で作る文言・盤面(game-clash-classic 17.1, 17.3, 17.4)。"""
import dataclasses
import io
import os
import tempfile
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import cli
from play_console.commands import build_menu
from play_console.console_io import Screen
from play_console.games import ENGINES, GAMES, get_game
from play_console.messages import REASON_TEXT, describe_invalid, help_text
from play_console.render import render_board, render_legend
from play_console.session import SessionConfig, make_input, run_session

import clash_engine
import clash_mock
from clash_bots import PRESETS, make_preset
from arena_interface.replay import read_jsonl
from arena_interface.validate import validate_replay

REAL_CAT = clash_engine.catalog(clash_engine.SCENARIOS["basic"])
MOCK_CAT = clash_mock.catalog(clash_mock.SCENARIOS["basic"])


def _play(argv_tail, script=None):
    """クラクラ型の疑似プレイを1回行い、(終了コード, 画面出力, stderr) を返す。"""
    out, err = io.StringIO(), io.StringIO()
    argv = ["clash", *argv_tail]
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


def _real_obs(player=0):
    m = clash_engine.Match(clash_engine.SCENARIOS["basic"])
    return m.observe(player)


class RegistryTests(unittest.TestCase):
    def test_clash_has_real_engine(self):
        self.assertEqual(ENGINES["clash"], ("mock", "real"))

    def test_default_is_mock(self):
        self.assertIs(get_game("clash"), GAMES["clash"])
        self.assertIs(GAMES["clash"].run_match, clash_mock.run_match)
        self.assertEqual(GAMES["clash"].default_opponent, "script")

    def test_real_clash_uses_real_engine(self):
        g = get_game("clash", "real")
        self.assertEqual((g.name, g.title, g.engine), ("clash", "クラクラ型", "real"))
        self.assertIs(g.run_match, clash_engine.run_match)
        self.assertIs(g.scenarios, clash_engine.SCENARIOS)
        sc = g.make_scenario("basic")
        self.assertEqual(g.catalog(sc), clash_engine.catalog(sc))
        self.assertEqual(g.default_opponent, "balanced")

    def test_real_policies_include_mock_policies_and_presets(self):
        g = get_game("clash", "real")
        self.assertEqual(list(g.policies), ["script", "random", "wait", *PRESETS])
        sc = g.make_scenario("basic")
        cat = clash_engine.catalog(sc)
        for name in PRESETS:
            obs = _real_obs(1)
            self.assertEqual(g.make_policy(name, sc, 1)(dict(obs)), make_preset(name, cat).decide(dict(obs)), name)


class CliTests(unittest.TestCase):
    def test_mock_output_unchanged_by_explicit_mock(self):
        args = ["--max-ticks", "40", "--autopilot", "script"]
        self.assertEqual(_play(args), _play(["--engine", "mock", *args]))

    def test_preset_names_only_with_real(self):
        code, _, err = _play(["--opponent", "rush", "--autopilot", "wait"])
        self.assertEqual(code, 2)
        self.assertIn("方針「rush」はありません", err)
        cfg, *_ = cli.parse_config(["clash", "--engine", "real", "--opponent", "turtle", "--autopilot", "rule_sample"])
        self.assertEqual((cfg.engine, cfg.opponent), ("real", "turtle"))


class RealMatchTests(unittest.TestCase):
    def test_real_match_runs_and_replay_is_valid(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "real.jsonl")
            code, out, err = _play(["--engine", "real", "--max-ticks", "120", "--autopilot", "rush",
                                    "--replay", path])
            self.assertEqual(code, 0, err)
            self.assertEqual(validate_replay(read_jsonl(path)), [])
        self.assertIn("エンジン: 本物(real)", out)
        self.assertIn("相手の方針: balanced", out)
        self.assertIn("[試合結果]", out)
        self.assertIn("#", out.split("[盤面]")[1].split("凡例")[0])

    def test_real_match_matches_engine_run_match(self):
        cfg = SessionConfig(game="clash", engine="real", max_ticks=150, opponent="turtle", interactive=False)
        inp = make_input(cfg, autopilot="rush")
        out = io.StringIO()
        self.assertEqual(run_session(cfg, inp, Screen(out)), 0)
        sc = dataclasses.replace(clash_engine.SCENARIOS["basic"], max_ticks=150)
        cat = clash_engine.catalog(sc)
        result = clash_engine.run_match([make_preset("rush", cat), make_preset("turtle", cat)], sc)
        w = result.summary["winner"]
        verdict = "引き分け" if w is None else ("あなたの勝ち" if w == 0 else "あなたの負け")
        self.assertIn(f"結果: {verdict}(終了 tick {result.summary['ticks']})", out.getvalue())
        pct = result.summary["destruction_pct"]
        self.assertIn(f"建物の破壊率(壊された割合): あなた {pct[0]}% / 相手 {pct[1]}%", out.getvalue())

    def test_new_reasons_shown_in_play(self):
        script = ["train soldier", "build barracks 3 3", "build barracks 3 5", "4 3 7", "10"]
        code, out, err = _play(["--engine", "real", "--max-ticks", "40", "--opponent", "wait"], script=script)
        self.assertEqual(code, 0, err)
        self.assertIn("訓練できませんでした: 兵舎がありません", out)
        self.assertIn("兵舎を建てました", out)
        self.assertIn("建設できませんでした: この建物は今のタウンホールのレベルではこれ以上建てられません(上限 1)", out)
        self.assertIn("入力: 10\n待機しました", out)


class RealTextTests(unittest.TestCase):
    def test_real_help_describes_real_rules(self):
        text = help_text("clash", REAL_CAT, _real_obs())
        for part in ("build barracks <x> <y>", "兵舎を建設(120円)",
                     "兵士を訓練(30円、訓練 4tick)", "弓兵を訓練(50円、訓練 6tick)",
                     "防衛塔 80/160", "鉱山 60/120", "壁 15/30", "兵舎 100/200", "タウンホール 250/500",
                     "壁は壊して進むか回り込みます", "ユニット同士も戦います", "壁を除く",
                     f"{REASON_TEXT['no_barracks']}: ", f"{REASON_TEXT['building_limit']}: ",
                     "防衛塔2 鉱山2 壁12 兵舎1", "#=地形"):
            self.assertIn(part, text)
        self.assertNotIn("ユニット同士は戦いません", text)
        self.assertNotIn("None", text)
        self.assertNotIn("?)", text.replace("help(h, ?)", ""))

    def test_mock_help_keeps_old_rules(self):
        text = help_text("clash", MOCK_CAT, {"player": 0})
        self.assertIn("ユニット同士は戦いません", text)
        self.assertNotIn("回り込", text)
        self.assertNotIn("#=", text)

    def test_reason_details_from_real_values(self):
        obs = _real_obs()
        up = describe_invalid("clash", "insufficient_money", {"action": "upgrade", "building_id": 1}, obs, REAL_CAT, 100)
        self.assertEqual(up, "強化できませんでした: 資金が足りません(必要 250円、所持 100円)")
        lim = describe_invalid("clash", "unit_limit", {"action": "train", "unit": "soldier"}, obs, REAL_CAT, 100)
        self.assertEqual(lim, "訓練できませんでした: ユニット数が上限に達しています(上限 10体)")


class RealBoardTests(unittest.TestCase):
    def test_obstacles_drawn(self):
        obs = _real_obs()
        board = render_board("clash", obs, REAL_CAT, 0)
        for x, y in obs["map"]["obstacles"]:
            self.assertEqual(board[2 + y][3 + x], "#")
        self.assertEqual(sum(r[3:].count("#") for r in board[2:]), len(obs["map"]["obstacles"]))

    def test_legend(self):
        self.assertIn("B=兵舎", render_legend("clash", REAL_CAT))
        self.assertIn("#=地形", render_legend("clash", REAL_CAT))
        self.assertNotIn("#=", render_legend("clash", MOCK_CAT))


class MenuTests(unittest.TestCase):
    def test_real_menu_numbers_include_barracks(self):
        menu = build_menu("clash", _real_obs(), REAL_CAT)
        self.assertEqual([(i.number, i.command) for i in menu], [
            (1, "build tower <x> <y>"), (2, "build mine <x> <y>"), (3, "build wall <x> <y>"),
            (4, "build barracks <x> <y>"), (5, "upgrade <建物ID>"), (6, "train soldier"), (7, "train archer"),
            (8, "deploy soldier <x> <y>"), (9, "deploy archer <x> <y>"), (10, "wait")])
        self.assertNotIn("?", " ".join(i.label for i in menu))

    def test_mock_menu_numbers_unchanged(self):
        obs = {"player": 0, "trained": 0, "available_actions": ["build", "upgrade", "train", "deploy", "wait"]}
        menu = build_menu("clash", obs, MOCK_CAT)
        self.assertEqual([i.number for i in menu], list(range(1, 10)))
        self.assertEqual(menu[3].label, "建物を強化(50円×現在のレベル、最大レベル 3)")


if __name__ == "__main__":
    unittest.main()
