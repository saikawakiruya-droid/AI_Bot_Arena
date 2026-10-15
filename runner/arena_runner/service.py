"""ArenaRunner: 登録・対戦・評価・採用の窓口(改善ループと CLI が使う Python API)。

- 保存先は data_dir(既定は runner/data/)の SQLite とリプレイ。保存先は最初に使うときに開く
- コンテナ実行の部品(backend)は、このコンストラクタからだけ差し替えられる(既定は DockerBackend)
"""
from __future__ import annotations

import pathlib
from typing import Any, Callable, Optional

from . import builtin_bots
from .errors import ConfigError
from .games import GameAdapter, get_game
from .sandbox.protocol import ContainerBackend, DockerStatus
from .settings import RunLimits, SandboxSettings, Settings, load_settings
from .store import EvaluationSummary, Store, VersionInfo
from .types import BotRef

DEFAULT_DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / "data"
STORE_FILE = "runner.sqlite3"


class ArenaRunner:
    def __init__(self, data_dir: Optional[pathlib.Path] = None, limits: RunLimits = RunLimits(),
                 sandbox: SandboxSettings = SandboxSettings(), backend: Optional[ContainerBackend] = None,
                 settings: Optional[Settings] = None) -> None:
        self.data_dir = pathlib.Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
        self.limits = limits
        self.sandbox = sandbox
        self.settings = settings if settings is not None else load_settings()
        if backend is None:
            from .sandbox.docker_backend import DockerBackend
            backend = DockerBackend(sandbox)
        self.backend: ContainerBackend = backend
        self._store: Optional[Store] = None

    # --- 開閉 ---
    @property
    def store(self) -> Store:
        if self._store is None:
            self._store = Store(self.data_dir / STORE_FILE, max_source_bytes=self.sandbox.max_source_bytes)
        return self._store

    def close(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None

    def __enter__(self) -> "ArenaRunner":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def games(self, game: str) -> GameAdapter:
        """ゲーム名→エンジンの窓口(設定の割り当てを使う)。"""
        return get_game(game, self.settings)

    # --- 状態 ---
    def docker_status(self) -> DockerStatus:
        return self.backend.check()

    # --- 版 ---
    def register_script(self, bot: str, source: str, parent: Optional[int] = None, note: str = "") -> BotRef:
        """AI生成スクリプトのソースを登録する。同じ内容は既存の版を返す(10.1, 10.2)。"""
        ref, _created = self.store.register_version(bot, source, parent, note)
        return ref

    def register_builtin(self, game: str, name: str, version: int, factory: Callable[[int, int], Any]) -> BotRef:
        """呼び出し側のコードとして信頼されるボットを組み込みボットとして追加する(同じプロセスで動く)。"""
        return builtin_bots.register_builtin(game, name, version, factory)

    def versions(self, bot: str) -> list[VersionInfo]:
        return self.store.list_versions(bot)

    def adopted(self, bot: str) -> Optional[BotRef]:
        return self.store.adopted(bot)

    def history(self, bot: str) -> list[EvaluationSummary]:
        return self.store.history(bot)

    def adopt(self, decision_id: int) -> BotRef:
        """採用と判定された判定の修正後の版を、採用中の版にする(10.3)。それ以外は ConfigError。"""
        info = self.store.get_decision(decision_id)
        if info.after.kind != "script":
            raise ConfigError(f"判定 {decision_id} の修正後の版 {info.after} は組み込みボットなので採用できません。",
                              "採用の記録は登録済みの AI生成スクリプトの版にだけ行えます。")
        self.store.adopt(info.after, decision_id)
        return info.after
