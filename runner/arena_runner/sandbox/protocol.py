"""コンテナ実行の契約(差し替え可能な部品、13.3)。

本番の実装は docker_backend.py の DockerBackend だけ。偽の実装はテスト側(tests/runner/fakes.py)にだけ置き、
本体のパッケージからは選べない。
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Literal, Optional, Protocol, runtime_checkable

from ..settings import SandboxSettings

ReceiveKind = Literal["line", "timeout", "eof", "oversize"]
_RECEIVE_KINDS = ("line", "timeout", "eof", "oversize")
STDERR_TAIL_BYTES = 4096   # 標準エラーの末尾として保持する大きさ(診断用)
LABEL_KEY = "arena-runner"  # 片付け用のラベルのキー


class ContainerExited(Exception):
    """コンテナ(受け渡しの相手)が終了していて、送れない・起動できない。"""


class DockerState(Enum):
    NOT_INSTALLED = "not_installed"
    DAEMON_DOWN = "daemon_down"
    IMAGE_MISSING = "image_missing"
    AVAILABLE = "available"


@dataclass(frozen=True)
class DockerStatus:
    state: DockerState
    server_version: Optional[str]
    message_ja: str             # 状態の説明
    hint_ja: Optional[str]      # 次の操作(導入・起動・イメージの取得コマンド)

    @property
    def available(self) -> bool:
        return self.state is DockerState.AVAILABLE


@dataclass(frozen=True)
class ContainerSpec:
    label: str                  # 片付け用のラベル値(実行ごとの ID)
    name: str                   # "arena-runner-<uuid>"
    settings: SandboxSettings
    created_at: float = 0.0     # 起動の時刻(UNIX 秒)。残骸の掃除で古さを判断するラベルに使う

    @classmethod
    def new(cls, label: str, settings: SandboxSettings, created_at: Optional[float] = None) -> "ContainerSpec":
        """新しいコンテナの名前(arena-runner-<uuid>)と起動の時刻をつけた起動の設定。"""
        return cls(label=label, name=f"{LABEL_KEY}-{uuid.uuid4().hex}", settings=settings,
                   created_at=time.time() if created_at is None else created_at)


@dataclass(frozen=True)
class ReceiveResult:
    kind: ReceiveKind
    line: Optional[str] = None

    def __post_init__(self) -> None:
        if self.kind not in _RECEIVE_KINDS:
            raise ValueError(f"ReceiveResult の種類 {self.kind!r} は {_RECEIVE_KINDS} のどれかにしてください。")


@dataclass(frozen=True)
class CompletedCommand:
    """コマンドの実行結果。コマンドが無い・時間切れでも例外にせず ok=False で返す。"""

    args: list[str]
    returncode: Optional[int]
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out


@runtime_checkable
class ContainerSession(Protocol):
    """起動済みのコンテナとの1行1 JSON の受け渡し。"""

    def send_line(self, line: str) -> None:
        """1行を送る。相手が終了していれば ContainerExited。"""
        ...

    def receive_line(self, timeout_s: float) -> ReceiveResult:
        """1行を受け取る。制限時間内に無ければ timeout、終了なら eof、行の上限超過なら oversize。"""
        ...

    def stderr_tail(self) -> str:
        """標準エラーの末尾(最大 4 KiB、診断用)。"""
        ...

    def close(self) -> None:
        """停止と削除。何度呼んでもよい(冪等)。"""
        ...


@runtime_checkable
class ContainerBackend(Protocol):
    """コンテナの実行環境(本番は Docker)。"""

    def check(self) -> DockerStatus:
        """利用可否の判定。外部への通信やイメージの取得をしない。"""
        ...

    def start(self, spec: ContainerSpec) -> ContainerSession:
        """新しいコンテナを起動する(1試合の1陣営ごとに1つ)。"""
        ...

    def cleanup_stale(self, label: Optional[str] = None) -> int:
        """ラベルつきの残骸(label を指定すればその値だけ)を削除し、削除した数を返す。"""
        ...


@runtime_checkable
class CommandRunner(Protocol):
    """外部コマンドの実行(本番は subprocess)。"""

    def run(self, args: list[str], timeout_s: float) -> CompletedCommand:
        """実行して結果を返す。時間切れ・コマンドが無い場合も例外にせず CompletedCommand で返す。"""
        ...

    def which(self, name: str) -> Optional[str]:
        """コマンドの場所。無ければ None。"""
        ...
