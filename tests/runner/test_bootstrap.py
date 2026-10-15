import importlib
import subprocess
import sys
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import ROOT, RUNNER_DIR, temp_dir

ENGINE_NAMES = ("run_match", "Scenario", "SCENARIOS", "catalog")


class BootstrapTests(unittest.TestCase):
    def test_package_and_subpackages_import(self):
        for name in ("arena_runner", "arena_runner.paths", "arena_runner.cli", "arena_runner.sandbox"):
            self.assertIsNotNone(importlib.import_module(name), name)
        self.assertTrue((RUNNER_DIR / "arena_runner" / "harness").is_dir())

    def test_package_import_makes_contract_and_engines_importable(self):
        import arena_runner  # noqa: F401
        for name in ("arena_interface", "battlecats_mock", "clash_mock"):
            self.assertIsNotNone(importlib.import_module(name), name)

    def test_engine_public_names_are_available(self):
        import arena_runner  # noqa: F401
        for mod_name in ("battlecats_mock", "clash_mock"):
            mod = importlib.import_module(mod_name)
            for attr in ENGINE_NAMES:
                self.assertIn(attr, mod.__all__, f"{mod_name}.{attr}")
                self.assertIsNotNone(getattr(mod, attr), f"{mod_name}.{attr}")
            self.assertTrue(callable(mod.run_match))
            self.assertTrue(callable(mod.catalog))
            self.assertGreater(len(mod.SCENARIOS), 0)

    def test_add_paths_finds_root_without_duplicates(self):
        from arena_runner import paths
        root = paths.add_paths()
        self.assertEqual(root.resolve(), ROOT.resolve())
        paths.add_paths()
        for d in paths.NODE_DIRS:
            self.assertTrue((root / d).is_dir(), d)
            self.assertEqual(sys.path.count(str(root / d)), 1, d)

    def test_cli_main_without_command_shows_usage(self):
        import contextlib
        import io
        from arena_runner.cli import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main([]), 0)
        self.assertIn("usage", out.getvalue().lower())

    def test_run_script_help(self):
        r = subprocess.run([sys.executable, str(RUNNER_DIR / "run.py"), "--help"],
                           capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("usage", r.stdout.lower())

    def test_data_dir_is_ignored_by_git(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("runner/data/", text.split())

    def test_tests_readme_lists_runner(self):
        text = (ROOT / "tests" / "README.md").read_text(encoding="utf-8")
        self.assertIn("tests/runner", text)
        own = (ROOT / "tests" / "runner" / "README.md").read_text(encoding="utf-8")
        for word in ("python -m unittest discover -s tests/runner", "Docker", "スキップ"):
            self.assertIn(word, own)

    def test_temp_dir_helper(self):
        d = temp_dir(self)
        self.assertTrue(d.is_dir())
        (d / "x.txt").write_text("ok", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
