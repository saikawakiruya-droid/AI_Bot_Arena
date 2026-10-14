"""人間がコンソールからモックエンジンの試合を1陣営ぶん操作する開発用ツール。

import 時に契約・モック・ダミーエージェントのフォルダを sys.path に足す。
"""
from . import bootstrap

bootstrap.add_paths()

from .cli import main  # noqa: E402

__all__ = ["main"]
