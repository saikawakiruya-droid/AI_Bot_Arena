"""1.1: 読み込みの仕組みとパッケージの骨組み・テストの補助。"""
import os
import pathlib
import subprocess
import sys
import unittest

import helpers
from helpers import LLM_DIR, ROOT


class BootstrapTests(unittest.TestCase):
    def test_find_root_finds_repository_root(self):
        from llm_agent import bootstrap
        self.assertEqual(bootstrap.find_root().resolve(), ROOT.resolve())

    def test_node_dirs_cover_contract_engines_and_runner(self):
        from llm_agent import bootstrap
        for d in ("arena-interface", "game-battlecats", "game-clash", "runner"):
            self.assertIn(d, bootstrap.NODE_DIRS)

    def test_add_paths_adds_each_dir_once(self):
        from llm_agent import bootstrap
        root = bootstrap.add_paths()
        bootstrap.add_paths()
        self.assertEqual(root.resolve(), ROOT.resolve())
        for d in bootstrap.NODE_DIRS:
            p = str(root / d)
            self.assertTrue((root / d).is_dir(), d)
            self.assertEqual(sys.path.count(p), 1, p)

    def test_add_paths_makes_contract_engines_and_runner_importable(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]);"
                "from llm_agent import bootstrap; bootstrap.add_paths();"
                "import arena_interface, battlecats_engine, clash_engine, arena_runner; print('ok')")
        r = subprocess.run([sys.executable, "-c", code, str(LLM_DIR)], capture_output=True, text=True,
                           encoding="utf-8", cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ok", r.stdout)

    def test_find_root_raises_japanese_error_outside_repository(self):
        from llm_agent import bootstrap
        with self.assertRaises(RuntimeError) as cm:
            bootstrap.find_root(pathlib.Path(os.path.abspath(os.sep)) / "no_such_dir" / "x.py")
        self.assertIn("ルート", str(cm.exception))


class PackageTests(unittest.TestCase):
    def test_package_public_names(self):
        import llm_agent
        from llm_agent.bot import DecisionRecord, LlmBot, LlmDecisionError
        from llm_agent.ollama_client import OllamaClient, OllamaError
        from llm_agent.settings import LlmConfigError, LlmSettings
        from llm_agent.stats import summarize_decisions
        expected = {"LlmBot": LlmBot, "LlmSettings": LlmSettings, "LlmConfigError": LlmConfigError,
                    "LlmDecisionError": LlmDecisionError, "DecisionRecord": DecisionRecord,
                    "OllamaClient": OllamaClient, "OllamaError": OllamaError,
                    "summarize_decisions": summarize_decisions}
        self.assertEqual(sorted(llm_agent.__all__), sorted(expected))
        for name, obj in expected.items():
            self.assertIs(getattr(llm_agent, name), obj, name)

    def test_import_does_not_load_runner_or_engines(self):
        # 読み込みパスにエンジンと runner があっても、パッケージの読み込みだけでは読み込まれない
        paths = [str(LLM_DIR)] + [str(ROOT / d) for d in ("arena-interface", "game-battlecats", "game-clash", "runner")]
        code = ("import sys; sys.path[:0] = sys.argv[1:]; import llm_agent;"
                "bad = [m for m in ('arena_runner', 'battlecats_engine', 'clash_engine', 'battlecats_bots', 'clash_bots')"
                " if m in sys.modules]; print('loaded=' + ','.join(bad))")
        r = subprocess.run([sys.executable, "-c", code, *paths], capture_output=True, text=True,
                           encoding="utf-8", cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "loaded=")

    def test_results_dir_is_ignored_by_git(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("agent-loop/llm/results/", text.split())


class HelperTests(unittest.TestCase):
    def test_paths_are_on_sys_path(self):
        for d in (helpers.LLM_DIR, helpers.LIVE_DIR, *(ROOT / n for n in helpers.NODE_DIRS)):
            self.assertIn(str(d), sys.path)
        for name in ("arena_interface", "battlecats_engine", "clash_engine", "arena_runner", "live_arena", "llm_agent"):
            __import__(name)

    def test_observations_are_valid_and_fresh(self):
        from arena_interface.validate import validate_observation
        for game, make in (("battlecats", helpers.battlecats_obs), ("clash", helpers.clash_obs)):
            obs = make()
            self.assertEqual(obs["game"], game)
            self.assertEqual(validate_observation(obs, game), [], game)
            obs["money"] = -1
            self.assertNotEqual(make()["money"], -1)    # 毎回新しい辞書

    def test_catalogs_come_from_real_engines(self):
        import battlecats_engine
        import clash_engine
        self.assertEqual(helpers.battlecats_catalog(), battlecats_engine.catalog("short"))
        self.assertEqual(helpers.clash_catalog(), clash_engine.catalog("short"))
        self.assertEqual(helpers.catalog_for("battlecats")["game"], "battlecats")
        self.assertEqual(helpers.catalog_for("clash")["game"], "clash")


if __name__ == "__main__":
    unittest.main()
