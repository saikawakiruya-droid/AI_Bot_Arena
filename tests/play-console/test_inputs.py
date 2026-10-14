import io
import os
import tempfile
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from play_console import inputs as i
from play_console.console_io import Screen
from play_console.games import get_game


def _screen():
    out, rec = io.StringIO(), io.StringIO()
    return Screen(out, rec), out, rec


def _ctx(stage="menu", obs=None, game="battlecats"):
    return i.InputContext(game=game, obs=obs or {}, stage=stage)


def _bc_obs(money=120):
    return {"game": "battlecats", "tick": 0, "player": 0, "money": money, "income": 10,
            "my_base_hp": 500, "enemy_base_hp": 500, "my_units": [], "enemy_units": [],
            "available_actions": ["spawn", "upgrade_income", "wait"]}


class ScriptInputTests(unittest.TestCase):
    def test_echoes_prompt_and_line_and_skips_blank_and_comment(self):
        s, out, rec = _screen()
        inp = i.ScriptInput(["# 最初の手", "", "   ", "spawn 剣士\n", "  # 注釈", "  2  \r\n"])
        self.assertEqual(inp.read("> ", _ctx(), s), "spawn 剣士")
        self.assertEqual(inp.read("x座標> ", _ctx("arg"), s), "2")
        self.assertEqual(out.getvalue(), "> spawn 剣士\nx座標> 2\n")
        self.assertEqual(rec.getvalue(), out.getvalue())

    def test_end_raises_input_ended_without_output(self):
        s, out, _ = _screen()
        inp = i.ScriptInput(["wait", "# おわり"])
        inp.read("> ", _ctx(), s)
        with self.assertRaises(i.InputEnded):
            inp.read("> ", _ctx(), s)
        with self.assertRaises(i.InputEnded):
            inp.read("> ", _ctx(), s)
        self.assertEqual(out.getvalue(), "> wait\n")

    def test_from_file_reads_utf8(self):
        fd, path = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("# コメント\nspawn 盾兵\nwait\n")
            inp = i.ScriptInput.from_file(path)
            s, out, _ = _screen()
            self.assertEqual(inp.read("> ", _ctx(), s), "spawn 盾兵")
            self.assertEqual(inp.read("> ", _ctx(), s), "wait")
        finally:
            os.remove(path)


class AutopilotInputTests(unittest.TestCase):
    def test_menu_returns_policy_action_as_command(self):
        g = get_game("battlecats")
        sc = g.make_scenario("basic")
        inp = i.AutopilotInput(g.make_policy("threshold", sc, 0), "threshold")
        s, out, rec = _screen()
        self.assertEqual(inp.read("> ", _ctx(obs=_bc_obs(120)), s), "spawn shield")
        self.assertEqual(inp.read("> ", _ctx(obs=_bc_obs(10)), s), "wait")
        self.assertEqual(out.getvalue(), "> spawn shield\n> wait\n")
        self.assertEqual(rec.getvalue(), out.getvalue())
        self.assertEqual(inp.name, "threshold")

    def test_clash_policy(self):
        g = get_game("clash")
        sc = g.make_scenario("basic")
        obs = {"game": "clash", "tick": 0, "player": 0, "money": 100, "income": 10, "my_base_hp": 400,
               "enemy_base_hp": 400, "my_units": [], "enemy_units": [],
               "available_actions": ["build", "upgrade", "train", "deploy", "wait"],
               "map": {"width": 20, "height": 12}, "my_buildings": [], "enemy_buildings": [], "trained": 0}
        inp = i.AutopilotInput(g.make_policy("script", sc, 0), "script")
        s, _, _ = _screen()
        self.assertEqual(inp.read("> ", _ctx(obs=obs, game="clash"), s), "build mine 2 1")

    def test_unconvertible_action_becomes_wait(self):
        inp = i.AutopilotInput(lambda obs: "not-an-action", "broken")
        s, _, _ = _screen()
        self.assertEqual(inp.read("> ", _ctx(obs=_bc_obs()), s), "wait")

    def test_confirm_is_no_and_replay_is_blank(self):
        calls = []
        inp = i.AutopilotInput(lambda obs: calls.append(obs) or {"action": "wait"}, "wait")
        s, out, _ = _screen()
        self.assertEqual(inp.read("投了しますか(y/n)> ", _ctx("confirm"), s), "n")
        self.assertEqual(inp.read("保存先> ", _ctx("replay"), s), "")
        self.assertEqual(calls, [])
        self.assertEqual(out.getvalue(), "投了しますか(y/n)> n\n保存先> \n")

    def test_never_ends(self):
        inp = i.AutopilotInput(lambda obs: {"action": "wait"}, "wait")
        s, _, _ = _screen()
        for _ in range(100):
            self.assertEqual(inp.read("> ", _ctx(obs=_bc_obs()), s), "wait")


class ChainedInputTests(unittest.TestCase):
    def test_switches_with_one_notice(self):
        auto = i.AutopilotInput(lambda obs: {"action": "wait"}, "wait")
        inp = i.ChainedInput([i.ScriptInput(["spawn archer"]), auto],
                             [i.script_end_notice("wait")])
        s, out, rec = _screen()
        self.assertEqual(inp.read("> ", _ctx(obs=_bc_obs()), s), "spawn archer")
        self.assertEqual(inp.read("> ", _ctx(obs=_bc_obs()), s), "wait")
        self.assertEqual(inp.read("> ", _ctx(obs=_bc_obs()), s), "wait")
        notice = "(入力スクリプトが終わりました。以降は自動操縦(wait)で進めます)"
        self.assertEqual(i.script_end_notice("wait"), notice)
        self.assertEqual(out.getvalue(), f"> spawn archer\n{notice}\n> wait\n> wait\n")
        self.assertEqual(out.getvalue().count(notice), 1)
        self.assertEqual(rec.getvalue(), out.getvalue())

    def test_default_notice_and_last_source_end(self):
        inp = i.ChainedInput([i.ScriptInput([]), i.ScriptInput(["wait"])])
        s, out, _ = _screen()
        self.assertEqual(inp.read("> ", _ctx(), s), "wait")
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], "> wait")
        with self.assertRaises(i.InputEnded):
            inp.read("> ", _ctx(), s)


class ConsoleInputTests(unittest.TestCase):
    def test_reads_line_and_copies_it_to_record_only(self):
        s, out, rec = _screen()
        inp = i.ConsoleInput(io.StringIO("spawn 剣士\r\nwait\n"))
        self.assertEqual(inp.read("> ", _ctx(), s), "spawn 剣士")
        self.assertEqual(inp.read("> ", _ctx(), s), "wait")
        self.assertEqual(out.getvalue(), "> > ")
        self.assertEqual(rec.getvalue(), "> spawn 剣士\n> wait\n")

    def test_eof_raises_input_ended(self):
        s, out, rec = _screen()
        inp = i.ConsoleInput(io.StringIO("wait"))
        self.assertEqual(inp.read("> ", _ctx(), s), "wait")
        with self.assertRaises(i.InputEnded):
            inp.read("> ", _ctx(), s)
        self.assertEqual(out.getvalue(), "> > \n")
        self.assertEqual(rec.getvalue(), "> wait\n> \n")

    def test_default_stream_is_stdin_at_read_time(self):
        import sys
        saved = sys.stdin
        sys.stdin = io.StringIO("q\n")
        try:
            s, _, _ = _screen()
            self.assertEqual(i.ConsoleInput().read("> ", _ctx(), s), "q")
        finally:
            sys.stdin = saved


if __name__ == "__main__":
    unittest.main()
