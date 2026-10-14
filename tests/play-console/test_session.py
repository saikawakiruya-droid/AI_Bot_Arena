"""Session: 1試合の実行(開始表示、人間と相手の配置、試合後の要約と結果、投了)。"""
import io
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import session
from play_console.console_io import Screen


def _run(game, lines=None, autopilot=None, **kw):
    """疑似プレイで1試合を回し、(終了コード, 画面出力) を返す。"""
    cfg = session.SessionConfig(game=game, **{"side": 0, "scenario": "short", "seed": None, "max_ticks": None,
                                              "opponent": None, "interactive": False, "replay_path": None, **kw})
    out = io.StringIO()
    inp = session.make_input(cfg, script_lines=lines, autopilot=autopilot)
    code = session.run_session(cfg, inp, Screen(out))
    return code, out.getvalue()


class StartDisplayTests(unittest.TestCase):
    def test_start_shows_game_side_opponent_scenario_seed_and_max_ticks(self):
        _, out = _run("battlecats", autopilot="threshold", side=1, seed=7, max_ticks=15, opponent="spawn")
        head = out.split("[前回からの出来事]")[0]
        for text in ("ゲーム: にゃんこ型(battlecats)", "あなたの陣営: 後手(1)", "相手の方針: spawn",
                     "シナリオ: short", "乱数シード: 7", "最大tick: 15"):
            self.assertIn(text, head)

    def test_defaults_come_from_game_and_scenario(self):
        _, out = _run("clash", autopilot="wait", scenario="basic", max_ticks=10)
        for text in ("ゲーム: クラクラ型(clash)", "あなたの陣営: 先手(0)", "相手の方針: script",
                     "シナリオ: basic", "乱数シード: 1", "最大tick: 10"):
            self.assertIn(text, out)


class FullMatchTests(unittest.TestCase):
    def test_both_games_and_both_sides_run_to_the_end(self):
        autopilots = {"battlecats": "threshold", "clash": "script"}
        for game, auto in autopilots.items():
            for side in (0, 1):
                with self.subTest(game=game, side=side):
                    code, out = _run(game, autopilot=auto, side=side, max_ticks=30)
                    self.assertEqual(code, 0)
                    self.assertIn(f"あなた: {'先手' if side == 0 else '後手'} ====", out)
                    tail = out.split("[最後の判断からの出来事]\n")[1]
                    self.assertIn("試合が終わりました(tick 30", tail)
                    self.assertIn("[試合結果]\n結果: ", tail)
                    self.assertIn("行動数 ", tail)
                    self.assertNotIn("投了", tail)

    def test_opponent_plays_the_other_side_with_its_policy(self):
        for side in (0, 1):
            with self.subTest(side=side):
                _, out = _run("battlecats", autopilot="wait", side=side, opponent="spawn", max_ticks=15)
                self.assertIn("相手: 剣士を召喚しました", out)
                self.assertNotIn("あなた: 剣士を召喚しました", out)

    def test_resign_shows_resignation_and_totals_at_that_point(self):
        for game in ("battlecats", "clash"):
            for side in (0, 1):
                with self.subTest(game=game, side=side):
                    code, out = _run(game, ["wait", "quit", "y"], side=side, scenario="basic")
                    self.assertEqual(code, 0)
                    tail = out.split("[最後の判断からの出来事]\n")[1]
                    self.assertIn("あなたが投了したため、試合を打ち切りました(打ち切った時点の集計)", tail)
                    self.assertIn("結果: ", tail)
                    self.assertIn("(終了 tick 5)", tail)

    def test_script_end_switches_to_wait_when_no_autopilot(self):
        code, out = _run("battlecats", ["spawn swordsman"])
        self.assertEqual(code, 0)
        self.assertIn(session.SCRIPT_END_WAIT, out)
        self.assertIn("[試合結果]", out)


if __name__ == "__main__":
    unittest.main()
