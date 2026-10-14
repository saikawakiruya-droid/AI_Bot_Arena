import importlib
import subprocess
import sys
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import ROOT, CONSOLE_DIR


class BootstrapTests(unittest.TestCase):
    def test_package_import_makes_nodes_importable(self):
        import play_console  # noqa: F401
        for name in ("arena_interface", "battlecats_mock", "clash_mock", "agent_mock"):
            self.assertIsNotNone(importlib.import_module(name), name)

    def test_add_paths_adds_node_dirs_without_duplicates(self):
        from play_console import bootstrap
        root = bootstrap.add_paths()
        self.assertEqual(root.resolve(), ROOT.resolve())
        bootstrap.add_paths()
        for d in bootstrap.NODE_DIRS:
            p = str(root / d)
            self.assertIn(p, sys.path)
            self.assertEqual(sys.path.count(p), 1, p)

    def test_find_root_has_node_dirs(self):
        from play_console import bootstrap
        root = bootstrap.find_root()
        for d in bootstrap.NODE_DIRS:
            self.assertTrue((root / d).is_dir(), d)

    def test_play_script_help(self):
        r = subprocess.run([sys.executable, str(CONSOLE_DIR / "play.py"), "--help"],
                           capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("usage", r.stdout.lower())
        self.assertIn("battlecats", r.stdout)

    def test_module_entry_help(self):
        r = subprocess.run([sys.executable, "-m", "play_console", "--help"],
                           capture_output=True, text=True, encoding="utf-8", cwd=str(CONSOLE_DIR))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("usage", r.stdout.lower())


if __name__ == "__main__":
    unittest.main()
