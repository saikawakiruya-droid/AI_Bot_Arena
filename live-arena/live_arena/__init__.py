"""開発者が自分のPC上で試合を観戦・操作するためのローカル Web サーバー(Live Arena)。

import 時に play-console と契約・モック・ダミーエージェントのフォルダを sys.path に足す。
"""
from . import bootstrap

bootstrap.add_paths()

from .cli import main  # noqa: E402

__all__ = ["main"]
