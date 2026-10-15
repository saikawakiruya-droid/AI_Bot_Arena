"""3.4 コンテナ内で動く受け渡しプログラム(harness/bot_host.py、2.5・3.1・3.3)。

文字列のストリームで動かす。ここで読み込むボットはテストが書いた信頼できるコード。
"""
import ast
import io
import json
import pathlib
import subprocess
import sys
import unittest

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.harness import bot_host
from arena_runner.sandbox.docker_backend import load_harness_source

HOST_PATH = pathlib.Path(bot_host.__file__).resolve()

DECIDE_FN = '''
def decide(obs):
    print("thinking", obs)
    return {"action": "spawn", "unit": "swordsman", "tick": obs["tick"]}
'''

BOT_CLASS = '''
class Bot:
    def __init__(self):
        self.calls = 0
    def decide(self, obs):
        self.calls += 1
        return {"action": "wait", "calls": self.calls}
'''


def _run(lines, err=None):
    inp = io.StringIO("".join(json.dumps(x) + "\n" if not isinstance(x, str) else x + "\n" for x in lines))
    out = io.StringIO()
    err = err if err is not None else io.StringIO()
    code = bot_host.serve(inp, out, err)
    return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue()


def _load(source):
    return {"type": "load", "source": source}


def _decide(seq, obs=None):
    return {"type": "decide", "seq": seq, "obs": obs if obs is not None else {"tick": seq}}


class LoadTests(unittest.TestCase):
    def test_decide_function(self):
        code, out, err = _run([_load(DECIDE_FN), _decide(1), _decide(2), {"type": "close"}])
        self.assertEqual(code, 0)
        self.assertEqual(out[0], {"type": "ready"})
        self.assertEqual(out[1], {"type": "action", "seq": 1,
                                  "action": {"action": "spawn", "unit": "swordsman", "tick": 1}})
        self.assertEqual(out[2]["seq"], 2)
        self.assertEqual(len(out), 3)
        self.assertIn("thinking", err)          # print は標準エラーへ逸らされる

    def test_bot_class_keeps_state(self):
        _, out, _ = _run([_load(BOT_CLASS), _decide(1), _decide(2)])
        self.assertEqual(out[0]["type"], "ready")
        self.assertEqual([o["action"]["calls"] for o in out[1:]], [1, 2])

    def test_missing_decide_is_load_error(self):
        code, out, _ = _run([_load("x = 1\n"), _decide(1)])
        self.assertEqual(code, 1)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["type"], "load_error")
        self.assertIn("decide", out[0]["error"])

    def test_syntax_error_is_load_error(self):
        _, out, _ = _run([_load("def decide(obs)\n    return 1\n")])
        self.assertEqual(out[0]["type"], "load_error")
        self.assertIn("SyntaxError", out[0]["error"])

    def test_exception_while_loading_is_load_error(self):
        for src in ("raise RuntimeError('broken')\n", "import sys\nsys.exit(5)\n",
                    "class Bot:\n    def __init__(self):\n        1/0\n    def decide(self, o):\n        return {}\n"):
            _, out, _ = _run([_load(src)])
            self.assertEqual(out[0]["type"], "load_error", src)
            self.assertLessEqual(len(out[0]["error"]), 200)

    def test_first_line_must_be_load(self):
        code, out, _ = _run([_decide(1)])
        self.assertEqual(code, 1)
        self.assertEqual(out[0]["type"], "load_error")
        code, out, _ = _run(["not json"])
        self.assertEqual(out[0]["type"], "load_error")

    def test_empty_input_stops_quietly(self):
        code, out, _ = _run([])
        self.assertEqual((code, out), (0, []))


class DecideTests(unittest.TestCase):
    def test_bot_exception_is_reported_with_seq_and_truncated(self):
        src = "def decide(obs):\n    raise ValueError('x' * 1000)\n"
        _, out, _ = _run([_load(src), _decide(7), _decide(8)])
        self.assertEqual(out[1]["type"], "error")
        self.assertEqual(out[1]["seq"], 7)
        self.assertTrue(out[1]["error"].startswith("ValueError"))
        self.assertLessEqual(len(out[1]["error"]), 200)
        self.assertEqual(out[2]["seq"], 8)        # 例外の後も続ける

    def test_unserializable_action_and_sys_exit_are_errors(self):
        src = ("import sys\n"
               "def decide(obs):\n"
               "    if obs['tick'] == 1:\n        return {'a': object()}\n"
               "    sys.exit(0)\n")
        _, out, _ = _run([_load(src), _decide(1), _decide(2), _decide(3)])
        self.assertEqual([o["type"] for o in out], ["ready", "error", "error", "error"])
        self.assertEqual([o["seq"] for o in out[1:]], [1, 2, 3])

    def test_print_does_not_break_protocol_lines(self):
        src = "print('loading')\ndef decide(obs):\n    print('{\"type\": \"action\", \"seq\": 99}')\n    return {}\n"
        _, out, err = _run([_load(src), _decide(1)])
        self.assertEqual(out, [{"type": "ready"}, {"type": "action", "seq": 1, "action": {}}])
        self.assertIn("loading", err)
        self.assertIn('"seq": 99', err)

    def test_bot_cannot_read_protocol_input(self):
        src = "import sys\ndef decide(obs):\n    return {'stolen': sys.stdin.read()}\n"
        _, out, _ = _run([_load(src), _decide(1), _decide(2)])
        self.assertEqual(out[1]["action"], {"stolen": ""})
        self.assertEqual(out[2]["seq"], 2)

    def test_streams_are_restored(self):
        before_out, before_in = sys.stdout, sys.stdin
        _run([_load(DECIDE_FN), _decide(1)])
        self.assertIs(sys.stdout, before_out)
        self.assertIs(sys.stdin, before_in)

    def test_close_and_eof_stop(self):
        code, out, _ = _run([_load(DECIDE_FN), {"type": "close"}, _decide(1)])
        self.assertEqual(code, 0)
        self.assertEqual(len(out), 1)
        code, out, _ = _run([_load(DECIDE_FN), _decide(1)])   # 入力の終わり
        self.assertEqual(code, 0)
        self.assertEqual(len(out), 2)

    def test_garbage_lines_are_ignored(self):
        _, out, _ = _run([_load(DECIDE_FN), "not json", {"type": "unknown"}, _decide(1)])
        self.assertEqual([o["type"] for o in out], ["ready", "action"])


class StandaloneTests(unittest.TestCase):
    def test_uses_only_stdlib_and_no_runner_modules(self):
        tree = ast.parse(HOST_PATH.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "相対 import は使わない")
                names = [node.module]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                self.assertIn(top, sys.stdlib_module_names, name)
                self.assertNotIn("arena", name)

    def test_backend_sends_this_file(self):
        self.assertEqual(load_harness_source(), HOST_PATH.read_text(encoding="utf-8"))

    def test_runs_as_single_source_with_python_c(self):
        """コンテナと同じ形(python -I -u -c <ソース>)で起動し、print が行を壊さないことを確かめる。"""
        lines = [_load(DECIDE_FN + "\nprint('top-level')\n"), _decide(1, {"tick": 1, "名前": "猫"}),
                 {"type": "close"}]
        stdin = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines).encode("utf-8")
        proc = subprocess.run([sys.executable, "-I", "-u", "-c", HOST_PATH.read_text(encoding="utf-8")],
                              input=stdin, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        out = [json.loads(x) for x in proc.stdout.decode("utf-8").splitlines()]
        self.assertEqual([o["type"] for o in out], ["ready", "action"])
        self.assertIn(b"top-level", proc.stderr)
        self.assertIn(b"thinking", proc.stderr)
        self.assertNotIn(b"\r\n", proc.stdout)


if __name__ == "__main__":
    unittest.main()
