"""runner のエラー型。str() は「原因 + 次に行う操作」の日本語。"""
from __future__ import annotations

from typing import Any


class RunnerError(Exception):
    """runner が利用者に返すエラーの基底。message_ja は原因、hint_ja は次に行う操作。"""

    def __init__(self, message_ja: str, hint_ja: str | None = None) -> None:
        self.message_ja = message_ja
        self.hint_ja = hint_ja
        super().__init__(self.__str__())

    def __str__(self) -> str:
        if self.hint_ja:
            return f"{self.message_ja} {self.hint_ja}"
        return self.message_ja


class ConfigError(RunnerError):
    """名前・条件・設定の誤り。"""


class LimitExceededError(RunnerError):
    """計画した試合数が上限を超えた(1試合も始めない)。"""

    @classmethod
    def for_matches(cls, planned: int, limit: int) -> "LimitExceededError":
        return cls(f"計画した試合数 {planned} が上限 {limit} を超えています。",
                   "相手・シナリオ・シードを減らすか上限を見直してください。")


class SandboxUnavailableError(RunnerError):
    """Docker が使えないため AI生成ボットを実行できない。status は Docker の状態(DockerStatus)。"""

    def __init__(self, message_ja: str, hint_ja: str | None = None, status: Any = None) -> None:
        self.status = status
        super().__init__(message_ja, hint_ja)


class StoreError(RunnerError):
    """保存先(SQLite・リプレイ)の読み書きの誤り。"""
