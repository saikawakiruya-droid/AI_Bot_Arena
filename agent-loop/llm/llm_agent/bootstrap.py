"""リポジトリのルートを探し、契約・本物のエンジン2種・runner のフォルダを sys.path に足す。"""
import pathlib
import sys

NODE_DIRS = ("arena-interface", "game-battlecats", "game-clash", "runner")


def find_root(start=None):
    """start(既定はこのファイル)から上へたどり、ノードのフォルダをすべて持つ最初のフォルダをルートとする。"""
    here = pathlib.Path(start or __file__).resolve()
    for cand in here.parents:
        if all((cand / d).is_dir() for d in NODE_DIRS):
            return cand
    raise RuntimeError("リポジトリのルート(arena-interface・game-battlecats・game-clash・runner を含むフォルダ)が見つかりません")


def add_paths():
    """ノードのフォルダを sys.path の先頭に足す(すでにあるものは足さない)。ルートを返す。"""
    root = find_root()
    for d in NODE_DIRS:
        p = str(root / d)
        if p not in sys.path:
            sys.path.insert(0, p)
    return root
