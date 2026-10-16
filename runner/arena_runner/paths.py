"""リポジトリのルートを探し、契約・両エンジンのモック・クラクラ型の本物(エンジンとボット)のフォルダを sys.path に足す。"""
from __future__ import annotations

import pathlib
import sys

NODE_DIRS: tuple[str, ...] = ("arena-interface", "game-battlecats/mock", "game-clash/mock", "game-clash")


def find_root() -> pathlib.Path:
    """このファイルから上へたどり、ノードのフォルダをすべて持つ最初のフォルダをルートとする。"""
    here = pathlib.Path(__file__).resolve()
    for cand in here.parents:
        if all((cand / d).is_dir() for d in NODE_DIRS):
            return cand
    raise RuntimeError("リポジトリのルート(arena-interface・game-battlecats/mock・game-clash/mock・game-clash を含むフォルダ)が見つかりません")


def add_paths() -> pathlib.Path:
    """ノードのフォルダを sys.path の先頭に足す(すでにあるものは足さない)。ルートを返す。"""
    root = find_root()
    for d in NODE_DIRS:
        p = str(root / d)
        if p not in sys.path:
            sys.path.insert(0, p)
    return root
