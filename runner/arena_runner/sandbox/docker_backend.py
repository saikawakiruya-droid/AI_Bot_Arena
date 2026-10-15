"""Docker の実行環境(DockerBackend): 利用可否の判定・起動・後片付け。

docker CLI を subprocess で呼ぶ。外部への通信・イメージの取得(pull)はしない。
"""
from __future__ import annotations

import shutil
import subprocess
from typing import Optional

from ..settings import SandboxSettings
from .protocol import CommandRunner, CompletedCommand, DockerState, DockerStatus

CHECK_COMMAND_TIMEOUT_S = 5.0                         # 判定の各コマンドの制限時間
CHECK_TOTAL_TIMEOUT_S = 2 * CHECK_COMMAND_TIMEOUT_S   # 判定の合計(10秒以内、4.3)
INSTALL_URL = "https://www.docker.com/products/docker-desktop/"
CHECK_COMMAND = "python runner/run.py check"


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


class DockerBackend:
    """本番のコンテナ実行環境(ContainerBackend の唯一の本番実装)。"""

    def __init__(self, settings: Optional[SandboxSettings] = None,
                 runner: Optional[CommandRunner] = None) -> None:
        self.settings = settings or SandboxSettings()
        self.runner: CommandRunner = runner or SubprocessCommandRunner()

    def check(self) -> DockerStatus:
        return check_docker(self.runner, self.settings.image)
