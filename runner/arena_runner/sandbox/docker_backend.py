"""Docker の実行環境(DockerBackend): 利用可否の判定・起動・後片付け。

docker CLI を subprocess で呼ぶ。外部への通信・イメージの取得(pull)はしない。
"""
from __future__ import annotations

import logging
import pathlib
import queue
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Optional

from ..settings import ABSOLUTE_LIMITS, SandboxSettings
from .protocol import (LABEL_KEY, STDERR_TAIL_BYTES, CommandRunner, CompletedCommand, ContainerExited,
                       ContainerSpec, DockerState, DockerStatus, ReceiveResult)

logger = logging.getLogger("arena_runner")

CHECK_COMMAND_TIMEOUT_S = 5.0                         # 判定の各コマンドの制限時間
CHECK_TOTAL_TIMEOUT_S = 2 * CHECK_COMMAND_TIMEOUT_S   # 判定の合計(10秒以内、4.3)
INSTALL_URL = "https://www.docker.com/products/docker-desktop/"
CHECK_COMMAND = "python runner/run.py check"
REMOVE_TIMEOUT_S = 15.0         # docker rm -f / docker ps の制限時間
EXIT_WAIT_S = 5.0               # close 後にプロセスの終了を待つ時間
STARTED_LABEL = f"{LABEL_KEY}.started"   # 起動の時刻(UNIX 秒)のラベル
# 実行の開始時の掃除で「動作中でも残骸」とみなす古さ。どの実行の最大の長さ(実行時間の絶対の上限 +
# 起動 + 1試合の考える時間)よりも長いので、同時に動いている別の実行のコンテナは消さない。
STALE_RUNNING_AGE_S = (ABSOLUTE_LIMITS["max_wall_seconds"] + ABSOLUTE_LIMITS["startup_timeout_s"]
                       + ABSOLUTE_LIMITS["match_think_budget_s"] + 3600)
MAX_PENDING_LINES = 64          # 受け取ったまま読まれていない行の上限(超えたら出力の氾濫として止める)
HARNESS_PATH = pathlib.Path(__file__).resolve().parents[1] / "harness" / "bot_host.py"


class SubprocessCommandRunner:
    """本番のコマンド実行。時間切れ・コマンドが無い場合も例外にせず結果で返す。"""

    def run(self, args: list[str], timeout_s: float) -> CompletedCommand:
        try:
            proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=timeout_s)
        except subprocess.TimeoutExpired as e:
            return CompletedCommand(list(args), None, _text(e.stdout), _text(e.stderr), timed_out=True)
        except OSError as e:
            return CompletedCommand(list(args), None, "", str(e))
        return CompletedCommand(list(args), proc.returncode, proc.stdout or "", proc.stderr or "")

    def which(self, name: str) -> Optional[str]:
        return shutil.which(name)


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def check_docker(runner: CommandRunner, image: str) -> DockerStatus:
    """Docker の状態を4つのどれかで返す(4.1〜4.3)。各コマンドは5秒、合計10秒以内。"""
    if runner.which("docker") is None:
        return DockerStatus(
            DockerState.NOT_INSTALLED, None,
            "Docker が見つかりません。AI生成ボットは Docker のコンテナの中でしか実行しません。",
            f"Docker Desktop を導入してから(入手先: {INSTALL_URL})`{CHECK_COMMAND}` で確認してください。")
    ver = runner.run(["docker", "version", "--format", "{{.Server.Version}}"], CHECK_COMMAND_TIMEOUT_S)
    server_version = ver.stdout.strip()
    if not ver.ok or not server_version:
        return DockerStatus(
            DockerState.DAEMON_DOWN, None,
            "Docker は導入済みですが動いていません。",
            f"Docker Desktop を起動し、起動が終わってから `{CHECK_COMMAND}` で確認してください。")
    img = runner.run(["docker", "image", "inspect", "--format", "{{.Id}}", image], CHECK_COMMAND_TIMEOUT_S)
    if not img.ok:
        return DockerStatus(
            DockerState.IMAGE_MISSING, server_version,
            f"実行用イメージ {image} がありません(runner はイメージを自動で取得しません)。",
            f"`docker pull {image}` を実行してから `{CHECK_COMMAND}` で確認してください。")
    return DockerStatus(DockerState.AVAILABLE, server_version,
                        f"Docker は使用可能です(エンジン {server_version}、イメージ {image})。", None)


def build_run_args(spec: ContainerSpec, harness_source: str) -> list[str]:
    """隔離の引数つきの docker run(2.1〜2.5)。マウント・ポート・特権は含めない。

    コンテナに渡るのは受け渡しプログラム(-c の引数)だけで、ボットのソースは標準入力の1行目で渡す。
    """
    s = spec.settings
    return [
        "docker", "run", "--rm", "-i",
        "--name", spec.name,
        "--label", f"{LABEL_KEY}={spec.label}",
        "--label", f"{STARTED_LABEL}={int(spec.created_at)}",
        "--network", "none",
        "--read-only",
        "--tmpfs", f"/tmp:rw,noexec,nosuid,size={s.tmpfs_size}",
        "--memory", s.memory,
        "--memory-swap", s.memory,
        "--cpus", s.cpus,
        "--pids-limit", str(s.pids_limit),
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", s.user,
        "--env", "PYTHONDONTWRITEBYTECODE=1",
        s.image,
        "python", "-I", "-u", "-c", harness_source,
    ]


def load_harness_source() -> str:
    """コンテナ内で動く受け渡しプログラム(harness/bot_host.py)のソース。"""
    return HARNESS_PATH.read_text(encoding="utf-8")


def _decode_line(chunk: bytes) -> str:
    return chunk.rstrip(b"\r\n").decode("utf-8", errors="replace")


class DockerSession:
    """起動したプロセス(docker run -i)と1行ずつ受け渡す(ContainerSession の本番実装)。

    標準出力は読み取りスレッドが readline(上限+1) で読みキューに積む(上限超過は oversize とし、行の残りは読み捨てる)。
    標準エラーは別スレッドで吸い出し末尾 4 KiB を保持する。close は stdin を閉じ、docker rm -f を実行し、
    プロセスの終了を待つ(冪等、2.7)。

    キューは max_pending_lines 行までに限る。ボットが要求されていない行を出し続けてキューがあふれたら
    (出力の氾濫)、読み取りをやめ、次の receive_line で oversize を返し以降は終了扱いにする
    (ホストのメモリが増え続けないように)。
    """

    def __init__(self, args: list[str], name: str, max_line_bytes: int, runner: CommandRunner,
                 popen: Callable[..., Any] = subprocess.Popen, max_pending_lines: int = MAX_PENDING_LINES) -> None:
        self.name = name
        self._max = max_line_bytes
        self._runner = runner
        self._queue: "queue.Queue[ReceiveResult]" = queue.Queue(maxsize=max(1, max_pending_lines))
        self.flooded = False
        self._eof = False
        self._closed = False
        self._lock = threading.Lock()
        self._stderr = bytearray()
        self._stderr_lock = threading.Lock()
        try:
            self.process = popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            raise ContainerExited(f"コンテナを起動できません({e})。") from e
        self._out_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._err_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._out_thread.start()
        self._err_thread.start()

    def _put(self, result: ReceiveResult) -> bool:
        """キューに積む。あふれたら出力の氾濫として印を付け False(読み取りをやめる)。"""
        try:
            self._queue.put_nowait(result)
            return True
        except queue.Full:
            if not self.flooded:
                self.flooded = True
                logger.warning("コンテナ %s が要求されていない行を出し続けたため、受け取りをやめます。", self.name)
            return False

    def pending_lines(self) -> int:
        """受け取ったまま読まれていない行の数。"""
        return self._queue.qsize()

    def _read_stdout(self) -> None:
        out = self.process.stdout
        try:
            while True:
                chunk = out.readline(self._max + 1)
                if not chunk:
                    break
                if chunk.endswith(b"\n") or len(chunk) <= self._max:
                    if not self._put(ReceiveResult("line", _decode_line(chunk))):
                        return
                    continue
                if not self._put(ReceiveResult("oversize")):
                    return
                while chunk and not chunk.endswith(b"\n"):   # 行の残りを読み捨てる
                    chunk = out.readline(self._max + 1)
        except (OSError, ValueError):
            pass
        self._put(ReceiveResult("eof"))

    def _read_stderr(self) -> None:
        err = self.process.stderr
        read = getattr(err, "read1", err.read)
        try:
            while True:
                chunk = read(4096)
                if not chunk:
                    break
                with self._stderr_lock:
                    self._stderr.extend(chunk)
                    del self._stderr[:-STDERR_TAIL_BYTES]
        except (OSError, ValueError):
            pass

    def send_line(self, line: str) -> None:
        if self._closed or self._eof or self.flooded or self.process.poll() is not None:
            raise ContainerExited("コンテナは終了しています。")
        try:
            self.process.stdin.write(line.encode("utf-8") + b"\n")
            self.process.stdin.flush()
        except (OSError, ValueError) as e:
            raise ContainerExited(f"コンテナに送れません({e})。") from e

    def receive_line(self, timeout_s: float) -> ReceiveResult:
        if self._closed or self._eof:
            return ReceiveResult("eof")
        if self.flooded:   # 出力の氾濫: 1回だけ異常として報告し、以降は終了扱い
            self._eof = True
            return ReceiveResult("oversize")
        try:
            result = self._queue.get(timeout=max(0.0, timeout_s))
        except queue.Empty:
            return ReceiveResult("timeout")
        if result.kind == "eof":
            self._eof = True
        return result

    def stderr_tail(self) -> str:
        with self._stderr_lock:
            return bytes(self._stderr).decode("utf-8", errors="replace")

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        try:
            self.process.stdin.close()
        except (OSError, ValueError):
            pass
        self._runner.run(["docker", "rm", "-f", self.name], REMOVE_TIMEOUT_S)
        try:
            self.process.wait(timeout=EXIT_WAIT_S)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self._out_thread.join(timeout=2.0)
        self._err_thread.join(timeout=2.0)
        for stream in (self.process.stdout, self.process.stderr):
            try:
                stream.close()
            except (OSError, ValueError):
                pass
        logger.info("コンテナ %s を停止・削除しました。", self.name)


class DockerBackend:
    """本番のコンテナ実行環境(ContainerBackend の唯一の本番実装)。"""

    def __init__(self, settings: Optional[SandboxSettings] = None,
                 runner: Optional[CommandRunner] = None, harness_source: Optional[str] = None,
                 popen: Callable[..., Any] = subprocess.Popen, clock: Callable[[], float] = time.time) -> None:
        self.settings = settings or SandboxSettings()
        self._clock = clock
        self.runner: CommandRunner = runner or SubprocessCommandRunner()
        self._harness_source = harness_source
        self._popen = popen

    def check(self) -> DockerStatus:
        return check_docker(self.runner, self.settings.image)

    def start(self, spec: ContainerSpec) -> DockerSession:
        if self._harness_source is None:
            self._harness_source = load_harness_source()
        args = build_run_args(spec, self._harness_source)
        sess = DockerSession(args, spec.name, spec.settings.max_line_bytes, self.runner, self._popen)
        logger.info("コンテナ %s を起動しました(ラベル %s)。", spec.name, spec.label)
        return sess

    def cleanup_stale(self, label: Optional[str] = None) -> int:
        """ラベルつきの残骸を docker rm -f で削除し、削除した数を返す。Docker が無ければ何もしない。

        - label を指定: その実行(自分)のコンテナをすべて消す(実行の終わり)
        - label を省略(実行の開始時): 同時に動いている別の実行のコンテナを消さないよう、終了済み(exited / dead)
          のものと、開始時刻のラベルが STALE_RUNNING_AGE_S より古いもの(どの実行の最大の長さも超える)だけを消す
        """
        if self.runner.which("docker") is None:
            return 0
        if label is not None:
            ps = self.runner.run(["docker", "ps", "-aq", "--filter", f"label={LABEL_KEY}={label}"], REMOVE_TIMEOUT_S)
            ids = ps.stdout.split() if ps.ok else []
        else:
            ids = self._stale_ids()
        if not ids:
            return 0
        rm = self.runner.run(["docker", "rm", "-f", *ids], REMOVE_TIMEOUT_S)
        if not rm.ok:
            logger.warning("残ったコンテナを削除できませんでした: %s", rm.stderr.strip()[:200])
            return 0
        logger.info("残ったコンテナを %d 個削除しました。", len(ids))
        return len(ids)

    def _stale_ids(self) -> list[str]:
        fmt = "{{.ID}}\t{{.State}}\t{{.Label \"" + STARTED_LABEL + "\"}}"
        ps = self.runner.run(["docker", "ps", "-a", "--filter", f"label={LABEL_KEY}", "--format", fmt],
                             REMOVE_TIMEOUT_S)
        if not ps.ok:
            return []
        now = self._clock()
        ids = []
        for line in ps.stdout.splitlines():
            parts = line.strip().split("\t")
            if not parts or not parts[0]:
                continue
            cid = parts[0]
            state = parts[1].strip().lower() if len(parts) > 1 else ""
            started = parts[2].strip() if len(parts) > 2 else ""
            if state in ("exited", "dead"):
                ids.append(cid)
                continue
            try:
                age = now - float(started)
            except ValueError:
                continue   # 開始時刻が分からない動作中・起動中のものは残す
            if age > STALE_RUNNING_AGE_S:
                ids.append(cid)
        return ids
