"""3.3 コンテナの起動引数(2.1〜2.5)と標準入出力の受け渡し(DockerSession)、残骸の掃除(2.7)。

受け渡しの部品は、テストが書いた信頼できるエコーのプログラムを Python で直接起動して確かめる(Docker は使わない)。
"""
import subprocess
import sys
import time
import unittest

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.sandbox.docker_backend import (STALE_RUNNING_AGE_S, STARTED_LABEL, DockerBackend, DockerSession,
                                                 build_run_args)
from arena_runner.sandbox.protocol import (LABEL_KEY, ContainerExited, ContainerSession,
                                           ContainerSpec)
from arena_runner.settings import SandboxSettings

from fakes import FakeCommandRunner

# テスト用のエコーのプログラム(信頼できるコード)。1行ごとに命令を解釈する。
ECHO = r'''
import sys, time
out = sys.stdout.buffer
for raw in sys.stdin.buffer:
    cmd = raw.decode().strip()
    if cmd.startswith("echo "):
        out.write(cmd[5:].encode() + b"\n")
    elif cmd == "sleep":
        time.sleep(1.0); out.write(b"woke\n")
    elif cmd == "big":
        out.write(b"a" * 70000 + b"\n" + b"after\n")
    elif cmd == "exact":
        out.write(b"b" * 65536 + b"\n")
    elif cmd == "err":
        sys.stderr.write("E" * 10000 + "TAIL-END"); sys.stderr.flush()
    elif cmd == "flood":
        for i in range(5000):
            out.write(b"spam %d\n" % i)
    elif cmd == "exit":
        sys.stderr.write("bye"); sys.stderr.flush(); out.flush(); sys.exit(3)
    out.flush()
'''
ECHO_ARGS = [sys.executable, "-u", "-c", ECHO]


def _spec(settings=None):
    return ContainerSpec.new("run-abc", settings or SandboxSettings())


class BuildRunArgsTests(unittest.TestCase):
    def setUp(self):
        self.spec = _spec()
        self.args = build_run_args(self.spec, "print('harness')")

    def _has_pair(self, flag, value):
        pairs = list(zip(self.args, self.args[1:]))
        self.assertIn((flag, value), pairs, f"{flag} {value} が無い: {self.args}")

    def test_isolation_flags(self):
        a = self.args
        self.assertEqual(a[:4], ["docker", "run", "--rm", "-i"])
        self._has_pair("--name", self.spec.name)
        self._has_pair("--label", f"{LABEL_KEY}=run-abc")
        self._has_pair("--network", "none")                                    # 2.1
        self.assertIn("--read-only", a)                                         # 2.2
        self._has_pair("--tmpfs", "/tmp:rw,noexec,nosuid,size=16m")
        self._has_pair("--memory", "256m")                                      # 2.4
        self._has_pair("--memory-swap", "256m")
        self._has_pair("--cpus", "1.0")
        self._has_pair("--pids-limit", "64")
        self._has_pair("--cap-drop", "ALL")                                     # 2.3
        self._has_pair("--security-opt", "no-new-privileges")
        self._has_pair("--user", "65534:65534")
        self._has_pair("--env", "PYTHONDONTWRITEBYTECODE=1")
        self.assertEqual(a[-6:], ["python:3.12-slim", "python", "-I", "-u", "-c", "print('harness')"])

    def test_no_mounts_ports_or_privileges(self):                              # 2.5
        forbidden = {"-v", "--volume", "--mount", "-p", "--publish", "-P", "--publish-all",
                     "--privileged", "--device", "--cap-add", "--network=host", "--pid", "--ipc",
                     "--volumes-from", "-w", "--workdir"}
        options = self.args[:self.args.index(self.spec.settings.image)]
        for arg in options:
            self.assertNotIn(arg, forbidden)
            self.assertFalse(arg.startswith(("--volume=", "--mount=", "--publish=", "--cap-add=")), arg)

    def test_settings_are_used(self):
        s = SandboxSettings(image="python:3.13-slim", memory="128m", cpus="0.5", pids_limit=32,
                            tmpfs_size="8m", user="1000:1000")
        args = build_run_args(_spec(s), "x")
        self.assertIn("python:3.13-slim", args)
        for v in ("128m", "0.5", "32", "/tmp:rw,noexec,nosuid,size=8m", "1000:1000"):
            self.assertIn(v, args)

    def test_spec_new_has_unique_names(self):
        a, b = _spec(), _spec()
        self.assertTrue(a.name.startswith("arena-runner-"))
        self.assertNotEqual(a.name, b.name)


class SessionTests(unittest.TestCase):
    def _session(self, max_line_bytes=65536):
        runner = FakeCommandRunner()
        sess = DockerSession(ECHO_ARGS, name="arena-runner-test", max_line_bytes=max_line_bytes,
                             runner=runner)
        self.addCleanup(sess.close)
        return sess, runner

    def test_is_container_session(self):
        sess, _ = self._session()
        self.assertIsInstance(sess, ContainerSession)

    def test_send_and_receive_lines(self):
        sess, _ = self._session()
        sess.send_line("echo hello")
        r = sess.receive_line(5.0)
        self.assertEqual((r.kind, r.line), ("line", "hello"))
        sess.send_line("echo こんにちは")
        self.assertEqual(sess.receive_line(5.0).line, "こんにちは")

    def test_timeout_then_late_line(self):
        sess, _ = self._session()
        sess.send_line("sleep")
        self.assertEqual(sess.receive_line(0.1).kind, "timeout")
        self.assertEqual(sess.receive_line(5.0).line, "woke")

    def test_oversize_line_is_reported_and_stream_recovers(self):
        sess, _ = self._session()
        sess.send_line("big")
        self.assertEqual(sess.receive_line(5.0).kind, "oversize")
        self.assertEqual(sess.receive_line(5.0).line, "after")
        sess.send_line("exact")                                  # ちょうど上限の行は受け取れる
        r = sess.receive_line(5.0)
        self.assertEqual(r.kind, "line")
        self.assertEqual(len(r.line), 65536)

    def test_flood_of_unrequested_lines_is_bounded_and_reported(self):
        runner = FakeCommandRunner()
        sess = DockerSession(ECHO_ARGS, name="arena-runner-test", max_line_bytes=65536, runner=runner,
                             max_pending_lines=8)
        self.addCleanup(sess.close)
        sess.send_line("flood")
        deadline = time.monotonic() + 10.0
        while not sess.flooded and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(sess.flooded)
        self.assertLessEqual(sess.pending_lines(), 8)            # ホストのメモリは増え続けない
        self.assertEqual(sess.receive_line(1.0).kind, "oversize")  # 異常として報告し、以降は終了扱い
        self.assertEqual(sess.receive_line(0.1).kind, "eof")
        with self.assertRaises(ContainerExited):
            sess.send_line("echo again")

    def test_peer_exit(self):
        sess, _ = self._session()
        sess.send_line("exit")
        self.assertEqual(sess.receive_line(5.0).kind, "eof")
        self.assertEqual(sess.receive_line(0.1).kind, "eof")
        with self.assertRaises(ContainerExited):
            sess.send_line("echo again")
        sess.close()
        self.assertIn("bye", sess.stderr_tail())

    def test_stderr_tail_keeps_last_4kib(self):
        sess, _ = self._session()
        sess.send_line("err")
        sess.send_line("echo sync")
        self.assertEqual(sess.receive_line(5.0).line, "sync")
        sess.close()
        tail = sess.stderr_tail()
        self.assertTrue(tail.endswith("TAIL-END"))
        self.assertLessEqual(len(tail.encode("utf-8")), 4096)

    def test_close_is_idempotent_and_removes_container(self):
        sess, runner = self._session()
        sess.send_line("echo x")
        self.assertEqual(sess.receive_line(5.0).line, "x")
        sess.close()
        sess.close()
        sess.close()
        self.assertEqual([a for a, _ in runner.calls], [["docker", "rm", "-f", "arena-runner-test"]])
        self.assertEqual(sess.receive_line(0.1).kind, "eof")
        with self.assertRaises(ContainerExited):
            sess.send_line("echo y")
        self.assertIsNotNone(sess.process.poll())

    def test_close_while_busy(self):
        sess, _ = self._session()
        sess.send_line("sleep")
        sess.close()
        self.assertIsNotNone(sess.process.poll())


class BackendTests(unittest.TestCase):
    def test_start_launches_build_run_args(self):
        launched = []

        def popen(args, **kw):
            launched.append(list(args))
            return subprocess.Popen(ECHO_ARGS, **kw)   # Docker の代わりにエコーのプログラムを起動する

        runner = FakeCommandRunner()
        backend = DockerBackend(runner=runner, harness_source="HARNESS", popen=popen)
        spec = _spec()
        sess = backend.start(spec)
        self.addCleanup(sess.close)
        self.assertEqual(launched, [build_run_args(spec, "HARNESS")])
        sess.send_line("echo ok")
        self.assertEqual(sess.receive_line(5.0).line, "ok")
        sess.close()
        self.assertIn(["docker", "rm", "-f", spec.name], [a for a, _ in runner.calls])

    def test_start_failure_is_container_exited(self):
        def popen(args, **kw):
            raise FileNotFoundError("docker")

        backend = DockerBackend(runner=FakeCommandRunner(), harness_source="H", popen=popen)
        with self.assertRaises(ContainerExited):
            backend.start(_spec())

    def test_run_args_carry_start_time_label(self):
        spec = ContainerSpec.new("run-abc", SandboxSettings(), created_at=1700000000.7)
        args = build_run_args(spec, "x")
        pairs = list(zip(args, args[1:]))
        self.assertIn(("--label", f"{STARTED_LABEL}=1700000000"), pairs)

    def test_cleanup_without_label_keeps_live_containers_of_other_runs(self):
        """実行の開始時の掃除は、終了済みのものと、どの実行にもありえないほど古いものだけを消す。"""
        now = 1_000_000.0
        runner = FakeCommandRunner(which={"docker": "/usr/bin/docker"})
        rows = [
            ("aaa", "exited", "999990"),                       # 終了済み → 消す
            ("bbb", "dead", "999990"),                         # 壊れた → 消す
            ("ccc", "running", "999000"),                      # 別の実行で動作中(新しい)→ 残す
            ("ddd", "created", "999995"),                      # 別の実行が起動中 → 残す
            ("eee", "running", str(int(now - STALE_RUNNING_AGE_S - 1))),  # 上限より古い → 消す
            ("fff", "running", ""),                            # 開始時刻の無い動作中 → 残す
        ]
        runner.on(["docker", "ps"], stdout="".join("\t".join(r) + "\n" for r in rows))
        runner.on(["docker", "rm"])
        backend = DockerBackend(runner=runner, clock=lambda: now)
        self.assertEqual(backend.cleanup_stale(), 3)
        ps_args = runner.calls[0][0]
        self.assertEqual(ps_args[:5], ["docker", "ps", "-a", "--filter", f"label={LABEL_KEY}"])
        self.assertEqual(runner.calls[1][0], ["docker", "rm", "-f", "aaa", "bbb", "eee"])

    def test_cleanup_without_label_nothing_stale(self):
        runner = FakeCommandRunner(which={"docker": "/usr/bin/docker"})
        runner.on(["docker", "ps"], stdout="\t".join(("ccc", "running", "999000")) + "\n")
        backend = DockerBackend(runner=runner, clock=lambda: 1_000_000.0)
        self.assertEqual(backend.cleanup_stale(), 0)
        self.assertEqual(len(runner.calls), 1)

    def test_stale_age_exceeds_longest_possible_run(self):
        from arena_runner.settings import ABSOLUTE_LIMITS
        longest = (ABSOLUTE_LIMITS["max_wall_seconds"] + ABSOLUTE_LIMITS["startup_timeout_s"]
                   + ABSOLUTE_LIMITS["match_think_budget_s"])
        self.assertGreater(STALE_RUNNING_AGE_S, longest)

    def test_cleanup_stale_by_label_and_nothing_left(self):
        runner = FakeCommandRunner(which={"docker": "/usr/bin/docker"})
        runner.on(["docker", "ps"], stdout="\n")
        backend = DockerBackend(runner=runner)
        self.assertEqual(backend.cleanup_stale("run-1"), 0)
        self.assertEqual(runner.calls, [(["docker", "ps", "-aq", "--filter", f"label={LABEL_KEY}=run-1"],
                                         runner.calls[0][1])])

    def test_cleanup_stale_without_docker_does_nothing(self):
        runner = FakeCommandRunner(which={})
        self.assertEqual(DockerBackend(runner=runner).cleanup_stale(), 0)
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
