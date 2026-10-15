"""Docker の実地テスト(2.1〜2.4, 2.6, 2.7, 3.2, 3.4, 13.4)。

本物の Docker で、隔離と後片付けを確かめる。Docker が使えない(未導入・停止中・イメージ未取得)ときは
理由つきで自動的にスキップする。動かすには Docker Desktop を起動し `docker pull python:3.12-slim` を済ませる。
"""
import unittest
import uuid

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner import ArenaRunner
from arena_runner.sandbox.docker_backend import DockerBackend, SubprocessCommandRunner, check_docker
from arena_runner.sandbox.protocol import LABEL_KEY, ContainerSpec
from arena_runner.sandbox.sandboxed_bot import SandboxDecisionError, SandboxedBot
from arena_runner.settings import RunLimits, SandboxSettings
from arena_runner.types import BotRef


def docker_status():
    """この PC の Docker の状態(例外を出さない。外部への通信やイメージの取得をしない)。"""
    try:
        return check_docker(SubprocessCommandRunner(), SandboxSettings().image)
    except Exception as e:  # 判定そのものの失敗もスキップの理由にする
        return type("Status", (), {"available": False, "message_ja": f"Docker の判定に失敗しました({e})"})()


STATUS = docker_status()
SKIP_REASON = (f"Docker が使えないため実地テストをスキップします: {STATUS.message_ja} "
               "Docker Desktop を起動し `docker pull python:3.12-slim` を済ませると実行されます。")

PROBE_SRC = '''
import os, socket, time

def decide(obs):
    probe = obs.get("probe")
    if probe == "network":
        try:
            socket.create_connection(("1.1.1.1", 53), timeout=2).close()
            return {"result": "connected"}
        except OSError:
            return {"result": "blocked"}
    if probe == "write":
        out = {}
        for path in ("/tmp/probe.txt", "/probe.txt", "/home/probe.txt"):
            try:
                with open(path, "w") as f:
                    f.write("x")
                out[path] = "ok"
            except OSError:
                out[path] = "denied"
        return {"result": out}
    if probe == "uid":
        return {"result": [os.getuid(), os.geteuid()]}
    if probe == "sleep":
        time.sleep(5)
        return {"result": "late"}
    return {"action": "wait"}
'''

MEMORY_HOG_SRC = '''
hog = []

def decide(obs):
    hog.append(bytearray(64 * 1024 * 1024))   # 判断ごとに 64MB を確保し、メモリの上限を超える
    return {"action": "wait"}
'''


def labeled_containers(label=None):
    selector = LABEL_KEY if label is None else f"{LABEL_KEY}={label}"
    r = SubprocessCommandRunner().run(["docker", "ps", "-aq", "--filter", f"label={selector}"], 15.0)
    return r.stdout.split()


@unittest.skipUnless(STATUS.available, SKIP_REASON)
class LiveSandboxTest(unittest.TestCase):
    def setUp(self):
        self.backend = DockerBackend()
        self.label = f"live-{uuid.uuid4().hex[:8]}"
        self.bots = []
        self.addCleanup(lambda: self.backend.cleanup_stale(self.label))

    def start_bot(self, source, limits=RunLimits(decision_timeout_s=3.0, startup_timeout_s=60.0)):
        session = self.backend.start(ContainerSpec.new(self.label, SandboxSettings()))
        bot = SandboxedBot(session, source, limits)
        self.addCleanup(bot.close)
        self.assertTrue(bot.start(), "コンテナの受け渡しプログラムが準備完了になりませんでした")
        return bot

    def test_network_is_blocked(self):
        self.assertEqual(self.start_bot(PROBE_SRC).decide({"probe": "network"}), {"result": "blocked"})

    def test_only_tmp_is_writable(self):
        result = self.start_bot(PROBE_SRC).decide({"probe": "write"})["result"]
        self.assertEqual(result["/tmp/probe.txt"], "ok")
        self.assertEqual(result["/probe.txt"], "denied")
        self.assertEqual(result["/home/probe.txt"], "denied")

    def test_runs_as_non_root(self):
        uid, euid = self.start_bot(PROBE_SRC).decide({"probe": "uid"})["result"]
        self.assertNotEqual(uid, 0)
        self.assertNotEqual(euid, 0)

    def test_decision_timeout_becomes_anomaly(self):
        bot = self.start_bot(PROBE_SRC, RunLimits(decision_timeout_s=1.0, startup_timeout_s=60.0))
        with self.assertRaises(SandboxDecisionError) as cm:
            bot.decide({"probe": "sleep"})
        self.assertEqual(cm.exception.kind, "timeout")

    def test_container_is_removed_after_close(self):
        bot = self.start_bot(PROBE_SRC)
        self.assertTrue(labeled_containers(self.label))
        bot.close()
        self.assertEqual(labeled_containers(self.label), [])


@unittest.skipUnless(STATUS.available, SKIP_REASON)
class LiveMatchTest(unittest.TestCase):
    def setUp(self):
        self.runner = ArenaRunner(data_dir=helpers.temp_dir(self), limits=RunLimits(startup_timeout_s=60.0))
        self.addCleanup(self.runner.close)

    def run_one(self, source, timeout_s=1.0):
        self.runner.limits = RunLimits(decision_timeout_s=timeout_s, startup_timeout_s=60.0)
        ref = self.runner.register_script(f"live_{uuid.uuid4().hex[:6]}", source)
        rep = self.runner.tournament("battlecats", [ref, BotRef("builtin", "rush", 1)], ["short"], [1])
        return ref, rep

    def test_memory_limit_kill_still_finishes_match(self):
        ref, rep = self.run_one(MEMORY_HOG_SRC)
        self.assertEqual(rep.matches, 2)
        self.assertEqual(rep.engine_errors, [])
        for record in rep.records:
            seat = record.spec.seats.index(ref)
            self.assertGreater(record.ticks, 0)
            self.assertGreater(record.seats[seat].anomalies, 0)
        self.assertEqual(labeled_containers(), [])

    def test_timeouts_become_wait_and_no_containers_remain(self):
        ref, rep = self.run_one("import time\n\ndef decide(obs):\n    time.sleep(2)\n    return {'action': 'wait'}\n")
        self.assertEqual(rep.engine_errors, [])
        for record in rep.records:
            seat = record.spec.seats.index(ref)
            kinds = record.seats[seat].anomaly_kinds
            self.assertGreater(kinds.get("timeout", 0) + kinds.get("halted", 0), 0)
        self.assertEqual(labeled_containers(), [])


class SkipReasonTest(unittest.TestCase):
    def test_skip_reason_is_japanese_with_next_steps(self):
        self.assertIn("Docker", SKIP_REASON)
        self.assertIn("docker pull python:3.12-slim", SKIP_REASON)
        self.assertIsInstance(STATUS.available, bool)


if __name__ == "__main__":
    unittest.main()
