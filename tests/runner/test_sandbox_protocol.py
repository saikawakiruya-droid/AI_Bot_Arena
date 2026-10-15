"""3.1 コンテナ実行の契約(ContainerBackend / ContainerSession / CommandRunner)と、テスト用の偽の部品。"""
import inspect
import json
import pathlib
import unittest

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.sandbox import protocol
from arena_runner.sandbox.protocol import (CommandRunner, CompletedCommand, ContainerBackend,
                                           ContainerExited, ContainerSession, ContainerSpec,
                                           DockerState, DockerStatus, ReceiveResult)
from arena_runner.settings import SandboxSettings

import fakes
from fakes import (EOF, OVERSIZE, FakeClock, FakeCommandRunner, FakeContainerBackend,
                   FakeContainerSession, reply)


def _spec(label="run1"):
    return ContainerSpec(label=label, name=f"arena-runner-{label}", settings=SandboxSettings())


def _public_methods(cls):
    return {n for n, v in vars(cls).items() if callable(v) and not n.startswith("_")}


class ContractTests(unittest.TestCase):
    def test_docker_states(self):
        self.assertEqual({s.value for s in DockerState},
                         {"not_installed", "daemon_down", "image_missing", "available"})
        st = DockerStatus(DockerState.AVAILABLE, "24.0.7", "使用可能です。", None)
        self.assertTrue(st.available)
        self.assertFalse(DockerStatus(DockerState.DAEMON_DOWN, None, "停止中", "起動して").available)

    def test_receive_result_kinds(self):
        self.assertEqual(ReceiveResult("line", "x").line, "x")
        self.assertIsNone(ReceiveResult("timeout").line)
        with self.assertRaises(ValueError):
            ReceiveResult("bogus")

    def test_value_types_are_frozen(self):
        spec = _spec()
        with self.assertRaises(Exception):
            spec.label = "other"  # type: ignore[misc]
        cmd = CompletedCommand(["docker"], 0, "out", "")
        self.assertTrue(cmd.ok)
        self.assertFalse(CompletedCommand(["docker"], 1).ok)
        self.assertFalse(CompletedCommand(["docker"], 0, timed_out=True).ok)

    def test_contract_operations(self):
        self.assertEqual(_public_methods(ContainerSession),
                         {"send_line", "receive_line", "stderr_tail", "close"})
        self.assertEqual(_public_methods(ContainerBackend), {"check", "start", "cleanup_stale"})
        self.assertEqual(_public_methods(CommandRunner), {"run", "which"})

    def test_container_exited_is_exception(self):
        self.assertTrue(issubclass(ContainerExited, Exception))


class FakesSatisfyContractTests(unittest.TestCase):
    def _assert_same_signatures(self, fake_cls, proto_cls):
        for name in _public_methods(proto_cls):
            self.assertTrue(hasattr(fake_cls, name), f"{fake_cls.__name__} に {name} が無い")
            want = list(inspect.signature(getattr(proto_cls, name)).parameters)
            got = list(inspect.signature(getattr(fake_cls, name)).parameters)
            self.assertEqual(got, want, f"{fake_cls.__name__}.{name} の引数が契約と違う")

    def test_fakes_match_protocols(self):
        self._assert_same_signatures(FakeContainerSession, ContainerSession)
        self._assert_same_signatures(FakeContainerBackend, ContainerBackend)
        self._assert_same_signatures(FakeCommandRunner, CommandRunner)
        backend = FakeContainerBackend()
        self.assertIsInstance(backend, ContainerBackend)
        self.assertIsInstance(backend.start(_spec()), ContainerSession)
        self.assertIsInstance(FakeCommandRunner(), CommandRunner)

    def test_backend_records_and_default_handshake(self):
        backend = FakeContainerBackend()
        self.assertEqual(backend.check().state, DockerState.AVAILABLE)
        sess = backend.start(_spec("a"))
        self.assertEqual(backend.started_specs[0].label, "a")
        sess.send_line(json.dumps({"type": "load", "source": "x"}))
        self.assertEqual(json.loads(sess.receive_line(1.0).line), {"type": "ready"})
        sess.send_line(json.dumps({"type": "decide", "seq": 3, "obs": {}}))
        got = json.loads(sess.receive_line(1.0).line)
        self.assertEqual(got, {"type": "action", "seq": 3, "action": {"action": "wait"}})
        self.assertEqual([json.loads(s)["type"] for s in sess.sent], ["load", "decide"])
        self.assertEqual(sess.receive_line(0.5).kind, "timeout")
        sess.close()
        sess.close()
        self.assertEqual(sess.close_count, 2)
        self.assertTrue(sess.closed)
        with self.assertRaises(ContainerExited):
            sess.send_line("{}")
        self.assertEqual(sess.receive_line(1.0).kind, "eof")

    def test_status_start_error_and_cleanup(self):
        down = DockerStatus(DockerState.NOT_INSTALLED, None, "Docker が見つかりません。", "導入してください。")
        backend = FakeContainerBackend(status=down, stale=3)
        self.assertIs(backend.check(), down)
        self.assertEqual(backend.check_calls, 1)
        self.assertEqual(backend.cleanup_stale("run1"), 3)
        self.assertEqual(backend.cleanup_stale(), 0)
        self.assertEqual(backend.cleanup_calls, ["run1", None])
        failing = FakeContainerBackend(start_error=ContainerExited("起動できません"))
        with self.assertRaises(ContainerExited):
            failing.start(_spec())

    def test_scripted_replies_delay_crash_and_oversize(self):
        clock = FakeClock()

        def responder(msg):
            if msg["type"] == "load":
                return [reply({"type": "ready"}, delay=0.2)]
            if msg["seq"] == 1:
                return [reply({"type": "action", "seq": 1, "action": {}}, delay=1.5)]
            if msg["seq"] == 2:
                return [reply("x" * 70000)]
            if msg["seq"] == 3:
                return [OVERSIZE]
            return [EOF]

        backend = FakeContainerBackend(responder=responder, clock=clock, stderr="Traceback ... boom")
        sess = backend.start(_spec())
        sess.send_line(json.dumps({"type": "load", "source": ""}))
        self.assertEqual(sess.receive_line(1.0).kind, "line")
        self.assertAlmostEqual(clock(), 0.2)
        sess.send_line(json.dumps({"type": "decide", "seq": 1, "obs": {}}))
        self.assertEqual(sess.receive_line(1.0).kind, "timeout")   # 1.5 秒の遅延 > 1.0
        self.assertAlmostEqual(clock(), 1.2)
        late = sess.receive_line(1.0)                                # 遅れて届く(残り 0.5 秒)
        self.assertEqual(json.loads(late.line)["seq"], 1)
        self.assertAlmostEqual(clock(), 1.7)
        sess.send_line(json.dumps({"type": "decide", "seq": 2, "obs": {}}))
        self.assertEqual(sess.receive_line(1.0).kind, "oversize")  # 上限 64 KiB を超える行
        sess.send_line(json.dumps({"type": "decide", "seq": 3, "obs": {}}))
        self.assertEqual(sess.receive_line(1.0).kind, "oversize")
        sess.send_line(json.dumps({"type": "decide", "seq": 4, "obs": {}}))
        self.assertEqual(sess.receive_line(1.0).kind, "eof")        # 異常終了
        self.assertEqual(sess.receive_line(1.0).kind, "eof")
        with self.assertRaises(ContainerExited):
            sess.send_line("{}")
        self.assertIn("boom", sess.stderr_tail())
        self.assertEqual(len(sess.sent), 5)

    def test_command_runner_records_calls(self):
        runner = FakeCommandRunner(which={"docker": "/usr/bin/docker"})
        runner.on(["docker", "version"], stdout="24.0.7\n")
        runner.on(["docker", "image"], returncode=1, stderr="No such image")
        runner.on(["docker", "ps"], timed_out=True)
        self.assertEqual(runner.which("docker"), "/usr/bin/docker")
        self.assertIsNone(runner.which("podman"))
        self.assertEqual(runner.run(["docker", "version", "--format", "x"], 5.0).stdout, "24.0.7\n")
        self.assertFalse(runner.run(["docker", "image", "inspect", "img"], 5.0).ok)
        self.assertTrue(runner.run(["docker", "ps"], 5.0).timed_out)
        self.assertEqual(runner.run(["docker", "pull", "img"], 5.0).returncode, 127)   # 登録していないコマンド
        self.assertEqual(runner.calls[0], (["docker", "version", "--format", "x"], 5.0))
        self.assertEqual(len(runner.calls), 4)
        self.assertEqual(runner.which_calls, ["docker", "podman"])


class FakesStayOutOfPackageTests(unittest.TestCase):
    def test_package_cannot_import_fakes(self):
        import importlib.util
        for name in ("arena_runner.fakes", "arena_runner.sandbox.fakes", "arena_runner.harness.fakes"):
            self.assertIsNone(importlib.util.find_spec(name), name)
        pkg_dir = pathlib.Path(protocol.__file__).resolve().parents[1]
        fakes_path = pathlib.Path(fakes.__file__).resolve()
        self.assertNotIn(pkg_dir, fakes_path.parents)
        for py in pkg_dir.rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            self.assertNotIn("import fakes", text, py.name)
            self.assertNotIn("from fakes", text, py.name)
            self.assertNotIn("class Fake", text, py.name)


if __name__ == "__main__":
    unittest.main()
