import importlib
import subprocess
import sys
import threading
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import LIVE_DIR, ROOT, GatedAgent


class BootstrapTests(unittest.TestCase):
    def test_package_import_makes_nodes_importable(self):
        import live_arena  # noqa: F401
        for name in ("play_console", "arena_interface", "battlecats_mock", "clash_mock", "agent_mock"):
            self.assertIsNotNone(importlib.import_module(name), name)

    def test_play_console_parts_are_loadable(self):
        import live_arena  # noqa: F401
        from play_console import commands, games, messages, render  # noqa: F401
        self.assertIn("battlecats", games.GAMES)
        self.assertIn("clash", games.GAMES)

    def test_dummy_agent_is_loadable(self):
        import live_arena  # noqa: F401
        from agent_mock import AgentMock, FixedPolicy
        self.assertEqual(AgentMock(FixedPolicy({"action": "wait"})).decide({"tick": 0}), {"action": "wait"})

    def test_add_paths_adds_dirs_without_duplicates(self):
        from live_arena import bootstrap
        root = bootstrap.add_paths()
        self.assertEqual(root.resolve(), ROOT.resolve())
        bootstrap.add_paths()
        for d in bootstrap.NODE_DIRS:
            p = str(root / d)
            self.assertTrue((root / d).is_dir(), d)
            self.assertEqual(sys.path.count(p), 1, p)
        self.assertIn("play-console", bootstrap.NODE_DIRS)

    def test_main_is_exported(self):
        import live_arena
        self.assertTrue(callable(live_arena.main))

    def test_live_script_help(self):
        r = subprocess.run([sys.executable, str(LIVE_DIR / "live.py"), "--help"],
                           capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("usage", r.stdout.lower())

    def test_module_entry_help(self):
        r = subprocess.run([sys.executable, "-m", "live_arena", "--help"],
                           capture_output=True, text=True, encoding="utf-8", cwd=str(LIVE_DIR))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("usage", r.stdout.lower())

    def test_runs_dir_is_ignored_by_git(self):
        text = (LIVE_DIR / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("runs/", text.split())

    def test_readme_states_local_only_without_auth(self):
        text = (LIVE_DIR / "README.md").read_text(encoding="utf-8")
        for word in ("認証", "127.0.0.1", "tests/live-arena", "play-console"):
            self.assertIn(word, text)


class GatedAgentTests(unittest.TestCase):
    def test_reply_is_held_until_released(self):
        agent = GatedAgent()
        out = []
        t = threading.Thread(target=lambda: out.append(agent.decide({"tick": 0})))
        t.start()
        self.assertTrue(agent.wait_called(1))
        t.join(0.05)
        self.assertTrue(t.is_alive())
        self.assertEqual(out, [])
        agent.release({"action": "spawn", "unit": "archer"})
        t.join(2)
        self.assertEqual(out, [{"action": "spawn", "unit": "archer"}])
        self.assertEqual(agent.calls, [{"tick": 0}])

    def test_release_error_raises(self):
        agent = GatedAgent()
        agent.release(error=RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            agent.decide({})

    def test_gate_timeout(self):
        agent = GatedAgent(gate_timeout=0.01)
        with self.assertRaises(TimeoutError):
            agent.decide({})


if __name__ == "__main__":
    unittest.main()
