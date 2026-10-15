"""3.2 Docker の利用可否の判定(4.1〜4.3)。偽のコマンド実行部品で4状態を確かめる。"""
import time
import unittest

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.sandbox.docker_backend import (CHECK_TOTAL_TIMEOUT_S, DockerBackend,
                                                 SubprocessCommandRunner, check_docker)
from arena_runner.sandbox.protocol import DockerState, DockerStatus
from arena_runner.settings import SandboxSettings

from fakes import FakeCommandRunner

IMAGE = SandboxSettings().image


def _runner(installed=True, version_ok=True, image_ok=True):
    r = FakeCommandRunner(which={"docker": "/usr/bin/docker" if installed else None})
    if version_ok:
        r.on(["docker", "version"], stdout="24.0.7\n")
    else:
        r.on(["docker", "version"], returncode=1,
             stderr="Cannot connect to the Docker daemon. Is the docker daemon running?")
    if image_ok:
        r.on(["docker", "image", "inspect"], stdout="[{}]")
    else:
        r.on(["docker", "image", "inspect"], returncode=1, stderr="No such image")
    return r


class DockerStatusTests(unittest.TestCase):
    def _assert_no_network_or_pull(self, runner):
        for args, _ in runner.calls:
            self.assertNotIn("pull", args)
            self.assertNotIn("run", args)
            self.assertNotIn("login", args)
            self.assertNotIn("search", args)
        self.assertLessEqual(sum(t for _, t in runner.calls), CHECK_TOTAL_TIMEOUT_S)
        self.assertLessEqual(CHECK_TOTAL_TIMEOUT_S, 10.0)

    def test_not_installed(self):
        r = _runner(installed=False)
        st = check_docker(r, IMAGE)
        self.assertEqual(st.state, DockerState.NOT_INSTALLED)
        self.assertIsNone(st.server_version)
        self.assertIn("Docker が見つかりません", st.message_ja)
        self.assertIn("Docker Desktop", st.hint_ja)
        self.assertIn("導入", st.hint_ja)
        self.assertEqual(r.calls, [])   # コマンドが無ければ何も実行しない

    def test_daemon_down(self):
        r = _runner(version_ok=False)
        st = check_docker(r, IMAGE)
        self.assertEqual(st.state, DockerState.DAEMON_DOWN)
        self.assertIn("動いていません", st.message_ja)
        self.assertIn("起動", st.hint_ja)
        self.assertEqual(len(r.calls), 1)
        self._assert_no_network_or_pull(r)

    def test_daemon_timeout_is_daemon_down(self):
        r = FakeCommandRunner(which={"docker": "/usr/bin/docker"})
        r.on(["docker", "version"], timed_out=True)
        self.assertEqual(check_docker(r, IMAGE).state, DockerState.DAEMON_DOWN)

    def test_empty_server_version_is_daemon_down(self):
        r = FakeCommandRunner(which={"docker": "/usr/bin/docker"})
        r.on(["docker", "version"], stdout="\n")
        self.assertEqual(check_docker(r, IMAGE).state, DockerState.DAEMON_DOWN)

    def test_image_missing(self):
        r = _runner(image_ok=False)
        st = check_docker(r, IMAGE)
        self.assertEqual(st.state, DockerState.IMAGE_MISSING)
        self.assertEqual(st.server_version, "24.0.7")
        self.assertIn(IMAGE, st.message_ja)
        self.assertIn(f"docker pull {IMAGE}", st.hint_ja)
        self._assert_no_network_or_pull(r)

    def test_available(self):
        r = _runner()
        st = check_docker(r, IMAGE)
        self.assertEqual(st.state, DockerState.AVAILABLE)
        self.assertTrue(st.available)
        self.assertEqual(st.server_version, "24.0.7")
        self.assertIn("使用可能", st.message_ja)
        self.assertIsNone(st.hint_ja)
        self.assertEqual([a[:3] for a, _ in r.calls],
                         [["docker", "version", "--format"], ["docker", "image", "inspect"]])
        self.assertEqual(r.calls[1][0][-1], IMAGE)
        self._assert_no_network_or_pull(r)

    def test_backend_check_uses_settings_image(self):
        r = _runner()
        backend = DockerBackend(SandboxSettings(image="python:3.13-slim"), runner=r)
        self.assertTrue(backend.check().available)
        self.assertEqual(r.calls[1][0][-1], "python:3.13-slim")


class RealEnvironmentTests(unittest.TestCase):
    """この PC の実際の状態を、例外なく 10 秒以内に4状態のどれかとして返す(Docker が無ければ未導入)。"""

    def test_real_check_is_clean_and_fast(self):
        t0 = time.monotonic()
        st = DockerBackend(runner=SubprocessCommandRunner()).check()
        self.assertIsInstance(st, DockerStatus)
        self.assertIn(st.state, list(DockerState))
        self.assertLess(time.monotonic() - t0, 10.5)
        if SubprocessCommandRunner().which("docker") is None:
            self.assertEqual(st.state, DockerState.NOT_INSTALLED)

    def test_subprocess_runner_missing_command_does_not_raise(self):
        res = SubprocessCommandRunner().run(["arena-runner-no-such-command-xyz"], 2.0)
        self.assertFalse(res.ok)


if __name__ == "__main__":
    unittest.main()
