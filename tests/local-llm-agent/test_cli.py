"""5.4: ベンチマークのコマンドと終了コード(偽の Ollama サーバー)。"""
import io
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import helpers
from helpers import LLM_DIR, ROOT
from fake_ollama import FakeOllama, reply

from llm_agent import cli
from llm_agent.bench import run as bench_run
from llm_agent.ollama_client import OllamaClient

NOW = datetime(2026, 10, 17, 12, 0, 0)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ParseTests(unittest.TestCase):
    def test_defaults(self):
        cfg, out, url = cli.parse_config(["--models", "qwen3:4b"])
        self.assertEqual(cfg.models, ("qwen3:4b",))
        self.assertEqual(cfg.game, "battlecats")
        self.assertEqual(cfg.scenarios, ("basic",))
        self.assertEqual(cfg.seeds, (1, 2))
        self.assertEqual(cfg.opponents, ("preset:counter",))
        self.assertIsNone(cfg.max_ticks)
        self.assertEqual(cfg.max_matches, 50)
        self.assertEqual(cfg.max_seconds, 7200.0)
        self.assertIs(cfg.settings.think, False)
        self.assertEqual(url, "http://127.0.0.1:11434")
        self.assertEqual(cfg.settings.base_url, url)
        self.assertEqual(pathlib.Path(out).resolve(), (ROOT / "agent-loop" / "llm" / "results").resolve())

    def test_clash_default_opponent_and_options(self):
        cfg, out, url = cli.parse_config([
            "--models", "a, b", "--game", "clash", "--scenarios", "short,wide", "--seeds", "3,4,5",
            "--max-ticks", "30", "--max-matches", "100", "--max-minutes", "1.5", "--think", "default",
            "--temperature", "0.7", "--max-tokens", "64", "--timeout", "9", "--recent-events", "3",
            "--num-ctx", "4096", "--with-reason", "--out", "x/y", "--ollama-url", "http://localhost:1234"])
        self.assertEqual(cfg.models, ("a", "b"))
        self.assertEqual(cfg.opponents, ("preset:balanced",))
        self.assertEqual(cfg.scenarios, ("short", "wide"))
        self.assertEqual(cfg.seeds, (3, 4, 5))
        self.assertEqual((cfg.max_ticks, cfg.max_matches, cfg.max_seconds), (30, 100, 90.0))
        s = cfg.settings
        self.assertIsNone(s.think)
        self.assertEqual((s.temperature, s.max_tokens, s.timeout_s, s.recent_events, s.num_ctx, s.with_reason),
                         (0.7, 64, 9.0, 3, 4096, True))
        self.assertEqual(url, "http://localhost:1234")
        self.assertEqual(pathlib.Path(out), pathlib.Path("x/y"))
        cfg2, _, _ = cli.parse_config(["--models", "a", "--think", "on"])
        self.assertIs(cfg2.settings.think, True)


class MainTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = pathlib.Path(self.tmp.name) / "results"

    def run_main(self, argv, **kw):
        stdout, stderr = io.StringIO(), io.StringIO()
        code = cli.main(argv, stdout=stdout, stderr=stderr, now=lambda: NOW, **kw)
        return code, stdout.getvalue(), stderr.getvalue()

    def saved(self):
        return sorted(p.name for p in self.out.glob("*")) if self.out.exists() else []


class ErrorExitTests(MainTestCase):
    def test_bad_arguments_exit_2_in_japanese_without_traceback(self):
        cases = [
            [],                                                           # --models が無い
            ["--models", "m1", "--seeds", "1,x"],
            ["--models", "m1", "--opponents", "nope"],
            ["--models", "m1", "--opponents", "builtin:nope"],
            ["--models", "m1", "--scenarios", "nope"],
            ["--models", "m1,m1"],
            ["--models", " , "],
            ["--models", "m1", "--max-ticks", "0"],
            ["--models", "m1", "--max-ticks", "abc"],
            ["--models", "m1", "--max-minutes", "0"],
            ["--models", "m1", "--temperature", "5"],
            ["--models", "m1", "--think", "maybe"],
            ["--models", "m1", "--game", "chess"],
            ["--models", "m1", "--ollama-url", "http://example.com:11434"],
            ["--models", "m1", "--max-matches", "3"],                     # 計画 4 試合 > 上限 3
        ]
        factory = mock.Mock(side_effect=AssertionError("サーバーに接続してはいけない"))
        for argv in cases:
            with self.subTest(argv=argv):
                code, out, err = self.run_main(argv + ["--out", str(self.out)], client_factory=factory)
                self.assertEqual(code, 2, err)
                self.assertNotIn("Traceback", err)
                self.assertRegex(err, r"[ぁ-んァ-ン一-龥]")
        factory.assert_not_called()
        self.assertEqual(self.saved(), [])

    def test_over_limit_message_has_count_and_limit(self):
        code, out, err = self.run_main(["--models", "m1", "--max-matches", "3", "--out", str(self.out)])
        self.assertEqual(code, 2)
        self.assertIn("4", err)
        self.assertIn("3", err)

    def test_no_server_exit_3(self):
        url = f"http://127.0.0.1:{free_port()}"
        code, out, err = self.run_main(["--models", "m1", "--ollama-url", url, "--out", str(self.out)])
        self.assertEqual(code, 3)
        self.assertIn("ollama serve", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.saved(), [])

    def test_missing_model_exit_3(self):
        with FakeOllama(models=("other:1b",)) as server:
            code, out, err = self.run_main(["--models", "m1", "--ollama-url", server.base_url,
                                            "--out", str(self.out)])
        self.assertEqual(code, 3)
        self.assertIn("m1", err)
        self.assertIn("other:1b", err)
        self.assertIn("ollama pull m1", err)


class RunExitTests(MainTestCase):
    def setUp(self):
        super().setUp()
        self.server = FakeOllama(models=("m1",), default=reply('{"action": "wait"}')).start()
        self.addCleanup(self.server.stop)
        self.argv = ["--models", "m1", "--scenarios", "short", "--seeds", "1", "--max-ticks", "6",
                     "--ollama-url", self.server.base_url, "--out", str(self.out)]

    def load_json(self):
        return json.loads(next(self.out.glob("*.json")).read_text(encoding="utf-8"))

    def test_unwritable_out_exit_4_in_japanese_without_traceback(self):
        blocker = pathlib.Path(self.tmp.name) / "not_a_folder"
        blocker.write_text("x", encoding="utf-8")            # 同名のファイルがあるとフォルダを作れない
        argv = [a if a != str(self.out) else str(blocker / "results") for a in self.argv]
        code, out, err = self.run_main(argv)
        self.assertEqual(code, cli.EXIT_SAVE_FAILED)
        self.assertEqual(code, 4)
        self.assertNotIn("Traceback", err)
        self.assertIn("保存できません", err)
        self.assertIn("--out", err)

    def test_completed_exit_0_saves_three_files(self):
        code, out, err = self.run_main(self.argv)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.saved(), ["bench_20261017-120000.json", "bench_20261017-120000.md",
                                        "bench_20261017-120000_decisions.jsonl"])
        self.assertIn("2 試合", out)                      # 計画の表示
        self.assertIn("1/2", out)                         # 進み具合
        self.assertIn("2/2", out)
        self.assertIn("ms", out)
        self.assertEqual(self.load_json()["status"], "completed")
        self.assertIn("bench_20261017-120000.md", out)    # 保存先の表示

    def test_client_factory_receives_url(self):
        urls = []

        def factory(url):
            urls.append(url)
            return OllamaClient(url)
        code, _, err = self.run_main(self.argv, client_factory=factory)
        self.assertEqual(code, 0, err)
        self.assertEqual(urls, [self.server.base_url])

    def test_truncated_exit_0_and_saved(self):
        code, out, err = self.run_main(self.argv + ["--max-minutes", "0.000001"])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(self.saved()), 3)
        self.assertEqual(self.load_json()["status"], "truncated")
        self.assertIn("打ち切り", out)

    def test_interrupted_exit_130_and_saved(self):
        with mock.patch.object(bench_run, "run_match", side_effect=KeyboardInterrupt):
            code, out, err = self.run_main(self.argv)
        self.assertEqual(code, 130)
        self.assertEqual(len(self.saved()), 3)
        self.assertEqual(self.load_json()["status"], "interrupted")
        self.assertNotIn("Traceback", err)


class LoadFailureExitTests(MainTestCase):
    def test_later_model_load_failure_saves_partial_and_exits_3(self):
        with FakeOllama(models=("m1", "m2"), default=reply('{"action": "wait"}')) as server:
            real = bench_run.warm_up

            def fake(model, cfg, client, scenario=None):
                if model == "m2":
                    raise bench_run.OllamaError("timeout", "ローカルLLMの応答が期限(300.0 秒)までに届きませんでした")
                return real(model, cfg, client, scenario)

            with mock.patch.object(bench_run, "warm_up", side_effect=fake):
                code, out, err = self.run_main(["--models", "m1,m2", "--scenarios", "short", "--seeds", "1",
                                                "--max-ticks", "6", "--ollama-url", server.base_url,
                                                "--out", str(self.out)])
        self.assertEqual(code, 3)
        self.assertEqual(len(self.saved()), 3)
        data = json.loads(next(self.out.glob("*.json")).read_text(encoding="utf-8"))
        self.assertTrue(data["partial"])
        self.assertIn("m2", data["load_failures"])
        self.assertEqual(len(data["matches"]), 2)
        self.assertIn("m2", err)
        self.assertIn("読み込み", err)
        self.assertNotIn("Traceback", err)


class LauncherTests(unittest.TestCase):
    def run_script(self, *args):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, str(LLM_DIR / "benchmark.py"), *args], capture_output=True,
                              text=True, encoding="utf-8", cwd=str(ROOT), env=env)

    def test_help(self):
        r = self.run_script("--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--models", r.stdout)
        self.assertIn("モデル", r.stdout)

    def test_error_exit_2_without_traceback(self):
        r = self.run_script("--models", "m1", "--seeds", "x")
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("シード", r.stderr)


if __name__ == "__main__":
    unittest.main()
