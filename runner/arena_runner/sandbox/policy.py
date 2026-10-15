"""BotFactory: ボットの種類→実行場所の強制(1.2〜1.6, 2.6, 4.4)。

- builtin(信頼できる組み込みボット): 登録表の factory を runner と同じプロセスで呼ぶ。Docker を確かめない
- script(AI生成スクリプト): 保存したソースで、呼ぶたびに新しいコンテナを起動して SandboxedBot にする

script を同じプロセスやコンテナ以外の場所で動かす分岐・設定・引数は存在しない(1.5)。
コンテナ実行の部品(backend)は必須で、差し替えられるのは Python API(ArenaRunner のコンストラクタ)からだけ。
"""
from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Iterable
from typing import Any, Optional

from ..builtin_bots import get_builtin
from ..errors import ConfigError, SandboxUnavailableError
from ..settings import RunLimits, SandboxSettings
from ..types import BOT_KINDS, BotRef
from .protocol import ContainerBackend, ContainerSpec, DockerState
from .sandboxed_bot import SandboxDecisionError, SandboxedBot

logger = logging.getLogger("arena_runner")

STATE_JA = {
    DockerState.NOT_INSTALLED: "Docker 未導入",
    DockerState.DAEMON_DOWN: "Docker は導入済みだがエンジンが動いていない",
    DockerState.IMAGE_MISSING: "実行用イメージが未取得",
    DockerState.AVAILABLE: "使用可能",
}


class InProcessBot:
    """組み込みボットの包み(同じプロセスで動く)。decide とフックは内側に委ね、close は何もしない。"""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def decide(self, obs: Any) -> Any:
        return self.inner.decide(obs)

    def __getattr__(self, name: str) -> Any:
        # on_events / on_action_result など内側が持つフックだけを見せる
        if name == "inner":
            raise AttributeError(name)
        return getattr(self.inner, name)

    def close(self) -> None:
        return None


class FailedStartBot:
    """コンテナを起動できなかった陣営。毎回 startup_failed の異常を送出し、エンジンが待機に置き換える。"""

    def __init__(self, detail: str) -> None:
        self.detail = detail

    def decide(self, obs: Any) -> Any:
        raise SandboxDecisionError("startup_failed", self.detail)

    def close(self) -> None:
        return None


def _check_kind(ref: BotRef) -> None:
    if ref.kind not in BOT_KINDS:
        raise ConfigError(f"ボット {ref.name!r} の種類 {ref.kind!r} は分かりません。",
                          f"選べる種類: {', '.join(BOT_KINDS)}(例: builtin:rush@1 / script:my_bot@3)。")


class BotFactory:
    def __init__(self, store: Any, backend: ContainerBackend, limits: RunLimits, settings: SandboxSettings,
                 label: Optional[str] = None) -> None:
        if backend is None:
            raise ConfigError("コンテナ実行の部品(backend)が指定されていません。",
                              "AI生成スクリプトボットはコンテナの中でしか動かしません。DockerBackend を渡してください。")
        self.store = store
        self.backend = backend
        self.limits = limits
        self.settings = settings
        self.label = label or uuid.uuid4().hex   # 片付け用のラベル値(実行ごとの ID)
        self._sources: dict[BotRef, str] = {}
        self._lock = threading.Lock()

    def load_sources(self, refs: Iterable[BotRef]) -> None:
        """script のソースを呼び出し側のスレッドで読んでおく(保存先は並行実行のスレッドから読まない)。"""
        for ref in refs:
            if ref.kind == "script":
                with self._lock:
                    if ref in self._sources:
                        continue
                source = self.store.get_source(ref)
                with self._lock:
                    self._sources[ref] = source

    def _source(self, ref: BotRef) -> str:
        with self._lock:
            cached = self._sources.get(ref)
        if cached is not None:
            return cached
        self.load_sources([ref])
        with self._lock:
            return self._sources[ref]

    def preflight(self, refs: Iterable[BotRef], game: str) -> None:
        """1試合目の前の検査。名前・版の誤りは ConfigError、script を含み Docker が使えなければ
        SandboxUnavailableError。組み込みだけなら Docker を確かめない(4.4)。"""
        refs = list(refs)
        scripts: list[BotRef] = []
        for ref in refs:
            _check_kind(ref)
            if ref.kind == "builtin":
                get_builtin(game, ref.name, ref.version)
            else:
                if not self.store.has_version(ref):
                    raise ConfigError(f"AI生成スクリプトボットの版 {ref} は登録されていません。",
                                      f"`versions {ref.name}` で登録済みの版を確かめてください。")
                scripts.append(ref)
        self.load_sources(scripts)
        if not scripts:
            return
        status = self.backend.check()
        if status.state is not DockerState.AVAILABLE:
            names = ", ".join(sorted({str(r) for r in scripts}))
            message = (f"AI生成スクリプトボット({names})を含む対戦は、Docker が使えないため1試合も始めません"
                       f"(状態: {STATE_JA.get(status.state, status.state.value)})。{status.message_ja}")
            raise SandboxUnavailableError(message, status.hint_ja, status=status)

    def create(self, ref: BotRef, game: str, seed: int, seat: int) -> Any:
        """1試合の1陣営のボットを作る。script は必ず新しいコンテナで動く(1.3, 2.6)。"""
        _check_kind(ref)
        if ref.kind == "builtin":
            entry = get_builtin(game, ref.name, ref.version)
            return InProcessBot(entry.factory(seed, seat))
        source = self._source(ref)
        spec = ContainerSpec.new(self.label, self.settings)
        try:
            session = self.backend.start(spec)
        except Exception as e:  # 起動できない陣営は試合を止めず、毎回の異常(待機)にする
            logger.warning("コンテナ %s を起動できませんでした(%s)。", spec.name, e)
            return FailedStartBot(f"コンテナを起動できませんでした({e})")
        bot = SandboxedBot(session, source, self.limits)
        bot.start()
        return bot
