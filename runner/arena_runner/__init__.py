"""対戦実行基盤(runner): AI生成ボットの隔離実行・総当たり対戦・評価と採用判定。

import 時に契約(arena-interface)と両エンジンのモックのフォルダを sys.path に足す。
"""
from . import paths

paths.add_paths()

from .errors import (ConfigError, LimitExceededError, RunnerError,  # noqa: E402
                     SandboxUnavailableError, StoreError)
from .settings import RunLimits, SandboxSettings  # noqa: E402
from .service import ArenaRunner  # noqa: E402

__all__ = ["ArenaRunner", "RunnerError", "ConfigError", "LimitExceededError", "SandboxUnavailableError", "StoreError",
           "RunLimits", "SandboxSettings"]
