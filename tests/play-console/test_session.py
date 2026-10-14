"""Session: 1試合の実行(開始表示、人間と相手の配置、試合後の要約と結果、投了)。"""
import io
import os
import tempfile
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import session
from play_console.console_io import Screen
from play_console.inputs import ConsoleInput

from arena_interface.replay import read_jsonl
from arena_interface.validate import validate_replay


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
                    events = tail.split("[試合結果]")[0]
                    self.assertIn("試合が終わりました(tick 5、あなたが投了)", events)
                    self.assertNotIn("引き分け", events)
                    self.assertIn("結果: ", tail)
                    self.assertIn("(終了 tick 5)", tail)

    def test_script_end_switches_to_wait_when_no_autopilot(self):
        code, out = _run("battlecats", ["spawn swordsman"])
        self.assertEqual(code, 0)
        self.assertIn(session.SCRIPT_END_WAIT, out)
        self.assertIn("[試合結果]", out)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_replay_is_saved_and_valid_for_both_games(self):
        for game, auto in (("battlecats", "threshold"), ("clash", "script")):
            with self.subTest(game=game):
                path = self._path(f"{game}.jsonl")
                code, out = _run(game, autopilot=auto, max_ticks=20, replay_path=path)
                self.assertEqual(code, 0)
                lines = read_jsonl(path)
                self.assertEqual(validate_replay(lines), [])
                self.assertEqual(lines[0]["game"], game)
                self.assertIn(f"リプレイを保存しました: {path}", out)
                self.assertLess(out.index("[試合結果]"), out.index("リプレイを保存しました"))

    def test_resigned_match_replay_is_valid(self):
        path = self._path("resign.jsonl")
        code, out = _run("clash", ["quit", "y"], scenario="basic", replay_path=path)
        self.assertEqual(code, 0)
        lines = read_jsonl(path)
        self.assertEqual(validate_replay(lines), [])
        self.assertEqual(lines[-1]["type"], "summary")

    def _interactive(self, text, **kw):
        cfg = session.SessionConfig(game="battlecats", scenario="short", interactive=True, **kw)
        out = io.StringIO()
        code = session.run_session(cfg, ConsoleInput(io.StringIO(text)), Screen(out))
        return code, out.getvalue()

    def test_interactive_asks_for_path_and_saves(self):
        path = self._path("asked.jsonl")
        code, out = self._interactive(f"quit\ny\n{path}\n")
        self.assertEqual(code, 0)
        self.assertIn(session.REPLAY_PROMPT, out)
        self.assertEqual(validate_replay(read_jsonl(path)), [])
        self.assertIn(f"リプレイを保存しました: {path}", out)

    def test_interactive_blank_answer_does_not_save(self):
        for text in ("quit\ny\n\n", "quit\ny\n"):  # 空欄、または入力の終端
            with self.subTest(text=text):
                code, out = self._interactive(text)
                self.assertEqual(code, 0)
                self.assertIn(session.REPLAY_PROMPT, out)
                self.assertIn("リプレイは保存しませんでした", out)
                self.assertEqual(os.listdir(self.tmp.name), [])

    def test_interactive_with_path_does_not_ask(self):
        path = self._path("given.jsonl")
        _, out = self._interactive("quit\ny\n", replay_path=path)
        self.assertNotIn(session.REPLAY_PROMPT, out)
        self.assertTrue(os.path.exists(path))

    def test_pseudo_play_without_path_does_not_ask(self):
        _, out = _run("battlecats", autopilot="wait")
        self.assertNotIn(session.REPLAY_PROMPT, out)
        self.assertNotIn("リプレイ", out)

    def test_unwritable_path_shows_reason_keeps_result_and_returns_1(self):
        path = os.path.join(self.tmp.name, "no_such_dir", "r.jsonl")
        code, out = _run("battlecats", autopilot="wait", replay_path=path)
        self.assertEqual(code, 1)
        self.assertIn("[試合結果]\n結果: ", out)
        self.assertIn(f"リプレイを保存できませんでした({path}): ", out)


class PseudoPlayEndToEndTests(unittest.TestCase):
    """疑似プレイの通し(入力スクリプト+自動操縦)。8.1, 8.2, 8.4, 8.6, 5.4"""

    SCRIPTS = {
        "battlecats": ["help", "status", "xyz", "spawn swordsman", "upgrade_income", "1", "wait"],
        "clash": ["help", "status", "xyz", "build mine 0 0", "train soldier", "wait"],
    }
    AUTOPILOTS = {"battlecats": "threshold", "clash": "script"}

    def test_script_then_autopilot_runs_to_the_end_for_both_games_and_sides(self):
        for game, lines in self.SCRIPTS.items():
            auto = self.AUTOPILOTS[game]
            for side in (0, 1):
                with self.subTest(game=game, side=side):
                    code, out = _run(game, lines, autopilot=auto, side=side, max_ticks=40)
                    self.assertEqual(code, 0)
                    for line in lines:
                        self.assertIn(f"> 番号かコマンドを入力: {line}\n", out)  # スクリプトの入力がエコーされる
                    notice = f"(入力スクリプトが終わりました。以降は自動操縦({auto})で進めます)"
                    self.assertIn(notice, out)
                    after = out.split(notice)[1]
                    self.assertIn("[試合結果]\n結果: ", after)
                    self.assertIn("試合が終わりました(tick 40", after)
                    self.assertNotIn("投了したため", after)

    def test_same_conditions_give_the_same_transcript(self):
        for game, lines in self.SCRIPTS.items():
            with self.subTest(game=game):
                kw = dict(autopilot=self.AUTOPILOTS[game], side=1, opponent="random", seed=3, max_ticks=40)
                first = _run(game, lines, **kw)
                second = _run(game, lines, **kw)
                self.assertEqual(first, second)

    def test_random_opponent_invalid_actions_appear_as_opponent_in_summary(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                _, out = _run(game, autopilot="wait", opponent="random", scenario="basic", seed=1, max_ticks=80)
                self.assertRegex(out, r"\n  相手: 無効な行動をしました\(理由: ")
                self.assertNotRegex(out, r"\n  あなた: 無効な行動をしました")


if __name__ == "__main__":
    unittest.main()
