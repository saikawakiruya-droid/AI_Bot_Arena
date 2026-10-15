"""対戦実行基盤(runner): AI生成ボットの隔離実行・総当たり対戦・評価と採用判定。

import 時に契約(arena-interface)と両エンジンのモックのフォルダを sys.path に足す。
"""
from . import paths

paths.add_paths()

__all__: list[str] = []
