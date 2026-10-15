"""テスト用の偽の部品(コンテナを使わない)。本体のパッケージ(arena_runner)には置かない。

- FakeContainerBackend / FakeContainerSession: テストが応答・遅延・異常終了・大きすぎる応答を決められる。
  起動の設定(started_specs)と閉じた回数(close_count)を記録する。
- FakeClock: 遅延を実際に待たずに進める時計。SandboxedBot の clock に渡して考える時間を決定的にする。
- FakeCommandRunner: 外部コマンドの実行を記録し、登録した結果を返す。
"""
from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Optional

import helpers  # noqa: F401  (sys.path の設定)

from arena_runner.sandbox.protocol import (STDERR_TAIL_BYTES, CompletedCommand, ContainerExited,
                                           ContainerSpec, DockerState, DockerStatus, ReceiveResult)

AVAILABLE_STATUS = DockerStatus(DockerState.AVAILABLE, "24.0.7", "Docker は使用可能です。", None)


class FakeClock:
    """呼ぶと現在の時刻(秒)を返す。advance で進める。"""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass
class Reply:
    """偽のコンテナが返す1つの出来事。kind は line / eof(異常終了)/ oversize。delay は届くまでの秒数。"""

    kind: str
    line: Optional[str] = None
    delay: float = 0.0


def reply(obj: Any, delay: float = 0.0) -> Reply:
    """1行の応答。obj が文字列ならそのまま、それ以外は JSON にする。"""
    line = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return Reply("line", line, delay)


EOF = Reply("eof")
OVERSIZE = Reply("oversize")


def default_responder(msg: Any) -> list[Reply]:
    """受け渡しプログラムの正常な振る舞い: load → ready、decide → 待機の行動。"""
    if not isinstance(msg, dict):
        return []
    if msg.get("type") == "load":
        return [reply({"type": "ready"})]
    if msg.get("type") == "decide":
        return [reply({"type": "action", "seq": msg.get("seq"), "action": {"action": "wait"}})]
    return []


Responder = Callable[[Any], list]


class FakeContainerSession:
    """送られた行ごとに responder が返した応答を順に届ける偽のコンテナ。"""

    def __init__(self, spec: ContainerSpec, responder: Optional[Responder] = None,
                 clock: Optional[FakeClock] = None, stderr: str = "") -> None:
        self.spec = spec
        self.responder = responder or default_responder
        self.clock = clock or FakeClock()
        self.stderr = stderr
        self.sent: list[str] = []
        self.close_count = 0
        self.closed = False
        self.exited = False
        self._pending: deque[Reply] = deque()

    def send_line(self, line: str) -> None:
        if self.closed or self.exited:
            raise ContainerExited("偽のコンテナは終了しています。")
        self.sent.append(line)
        try:
            msg = json.loads(line)
        except ValueError:
            msg = line
        for r in self.responder(msg) or []:
            self._pending.append(Reply(r.kind, r.line, r.delay))

    def receive_line(self, timeout_s: float) -> ReceiveResult:
        if self.closed or self.exited:
            return ReceiveResult("eof")
        if not self._pending:
            self.clock.advance(timeout_s)
            return ReceiveResult("timeout")
        head = self._pending[0]
        if head.delay > timeout_s:
            head.delay -= timeout_s
            self.clock.advance(timeout_s)
            return ReceiveResult("timeout")
        self._pending.popleft()
        self.clock.advance(head.delay)
        if head.kind == "eof":
            self.exited = True
            return ReceiveResult("eof")
        if head.kind == "oversize":
            return ReceiveResult("oversize")
        if len(head.line.encode("utf-8")) > self.spec.settings.max_line_bytes:
            return ReceiveResult("oversize")
        return ReceiveResult("line", head.line)

    def stderr_tail(self) -> str:
        return self.stderr.encode("utf-8")[-STDERR_TAIL_BYTES:].decode("utf-8", errors="replace")

    def close(self) -> None:
        self.close_count += 1
        self.closed = True


class FakeContainerBackend:
    """偽のコンテナ実行環境。check の状態、start の失敗、残骸の数をテストが決める。"""

    def __init__(self, status: DockerStatus = AVAILABLE_STATUS, responder: Optional[Responder] = None,
                 clock: Optional[FakeClock] = None, stderr: str = "",
                 start_error: Optional[BaseException] = None, stale: int = 0) -> None:
        self.status = status
        self.responder = responder
        self.clock = clock or FakeClock()
        self.stderr = stderr
        self.start_error = start_error
        self.stale = stale
        self.check_calls = 0
        self.started_specs: list[ContainerSpec] = []
        self.sessions: list[FakeContainerSession] = []
        self.cleanup_calls: list[Optional[str]] = []

    def check(self) -> DockerStatus:
        self.check_calls += 1
        return self.status

    def start(self, spec: ContainerSpec) -> FakeContainerSession:
        self.started_specs.append(spec)
        if self.start_error is not None:
            raise self.start_error
        sess = FakeContainerSession(spec, self.responder, self.clock, self.stderr)
        self.sessions.append(sess)
        return sess

    def cleanup_stale(self, label: Optional[str] = None) -> int:
        self.cleanup_calls.append(label)
        removed, self.stale = self.stale, 0
        return removed


class FakeCommandRunner:
    """外部コマンドの偽の実行。on(先頭の引数, ...) で結果を登録し、呼ばれた引数と制限時間を記録する。"""

    def __init__(self, which: Optional[dict[str, Optional[str]]] = None) -> None:
        self._which = dict(which or {})
        self._rules: list[tuple[list[str], dict]] = []
        self.calls: list[tuple[list[str], float]] = []
        self.which_calls: list[str] = []

    def on(self, prefix: list[str], returncode: int = 0, stdout: str = "", stderr: str = "",
           timed_out: bool = False) -> None:
        self._rules.append((list(prefix), dict(returncode=None if timed_out else returncode,
                                                stdout=stdout, stderr=stderr, timed_out=timed_out)))

    def run(self, args: list[str], timeout_s: float) -> CompletedCommand:
        self.calls.append((list(args), timeout_s))
        for prefix, result in self._rules:
            if args[:len(prefix)] == prefix:
                return CompletedCommand(list(args), **result)
        return CompletedCommand(list(args), 127, "", "偽のコマンド実行部品: 登録されていないコマンド")

    def which(self, name: str) -> Optional[str]:
        self.which_calls.append(name)
        return self._which.get(name)
