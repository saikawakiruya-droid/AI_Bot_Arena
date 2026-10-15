"""起動コマンド(live_arena.cli)のテスト。

- 起動すると画面のアドレスと「認証なし・このPCの中だけ」を日本語で表示する(11.2, 11.3)。
- ポート使用中は日本語の理由を表示して終了コード 2(11.4)。
- 保存先とポートを指定できる。
サーバーは on_ready の中で確かめ、戻ると必ず止まる。起動スクリプトの実行も1回だけ確かめる。
"""
import io
import json
import pathlib
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

import helpers
from live_arena import cli


def http(url, body=None, timeout=5.0):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class CliTest(unittest.TestCase):
    def run_main(self, argv, on_ready=None):
        out = io.StringIO()
        code = cli.main(argv, stdout=out, on_ready=on_ready)
        return code, out.getvalue()

    def test_startup_message_and_page(self):
        seen = {}

        def ready(server):
            seen["port"] = server.port
            seen["page"] = http(server.url)

        code, text = self.run_main(["--port", "0"], ready)
        self.assertEqual(code, 0)
        self.assertEqual(seen["page"][0], 200)
        self.assertIn(b"Live Arena", seen["page"][1])
        self.assertIn(f"http://127.0.0.1:{seen['port']}/ を開いてください", text)
        self.assertIn("認証はありません。このPCの中だけで使ってください", text)
        with socket.socket() as s:            # 戻ったときには止まっている
            s.bind(("127.0.0.1", seen["port"]))

    def test_port_and_out_dir(self):
        port = free_port()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out_dir = pathlib.Path(tmp.name) / "saved"
        seen = {}

        def ready(server):
            base = f"http://127.0.0.1:{port}"
            seen["port"] = server.port
            doc = {"game": "battlecats", "scenario": "basic", "seed": 1, "max_ticks": 10, "speed": "max"}
            self.assertEqual(http(base + "/api/match", doc)[0], 200)
            self.assertEqual(http(base + "/api/control", {"command": "end"})[0], 200)
            end = time.monotonic() + 5.0
            while time.monotonic() < end:
                snap = json.loads(http(base + "/api/state")[1])
                if snap.get("saved") or snap.get("save_error"):
                    break
                time.sleep(0.01)
            seen["snap"] = snap

        code, text = self.run_main(["--port", str(port), "--out", str(out_dir)], ready)
        self.assertEqual(code, 0, text)
        self.assertEqual(seen["port"], port)
        self.assertIsNone(seen["snap"]["save_error"])
        folders = [p for p in out_dir.iterdir() if p.is_dir()]
        self.assertEqual(len(folders), 1)
        self.assertTrue((folders[0] / "match_log.jsonl").is_file())
        self.assertTrue((folders[0] / "replay.jsonl").is_file())

    def test_default_out_dir(self):
        self.assertEqual(cli.DEFAULT_OUT, helpers.LIVE_DIR / "runs")
        self.assertEqual(cli.DEFAULT_PORT, 8780)

    def test_port_in_use_exits_2(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen(1)
            port = busy.getsockname()[1]
            called = []
            code, text = self.run_main(["--port", str(port)], called.append)
        self.assertEqual(code, 2)
        self.assertEqual(called, [])
        self.assertIn(f"ポート {port}", text)
        self.assertIn("使用中", text)
        self.assertNotIn("を開いてください", text)

    def test_bad_port_is_rejected(self):
        for value in ("70000", "-1", "abc"):
            with self.subTest(value=value):
                err = io.StringIO()
                stderr, sys.stderr = sys.stderr, err
                try:
                    code, _ = self.run_main(["--port", value], lambda s: self.fail("起動してはいけません"))
                finally:
                    sys.stderr = stderr
                self.assertEqual(code, 2)


class LauncherScriptTest(unittest.TestCase):
    def test_live_py_starts_and_serves_page(self):
        proc = subprocess.Popen([sys.executable, str(helpers.LIVE_DIR / "live.py"), "--port", "0"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=str(helpers.ROOT),
                                env=dict(__import__("os").environ, PYTHONIOENCODING="utf-8"))
        self.addCleanup(self._stop, proc)
        lines = queue.Queue()

        def pump():
            for raw in proc.stdout:
                lines.put(raw.decode("utf-8", "replace"))

        threading.Thread(target=pump, daemon=True).start()
        url = None
        end = time.monotonic() + 10.0
        while url is None and time.monotonic() < end:
            try:
                line = lines.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                break
            if "http://127.0.0.1:" in line:
                url = line[line.index("http://"):].split()[0]
        self.assertIsNotNone(url, "起動表示にアドレスがありません")
        status, body = http(url)
        self.assertEqual(status, 200)
        self.assertIn(b"<!doctype html>", body.lower())

    @staticmethod
    def _stop(proc):
        proc.kill()
        proc.wait(timeout=5.0)
        proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
