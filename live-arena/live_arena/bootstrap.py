"""リポジトリのルートを探し、play-console と契約・エンジン(本物とモック)・ダミーエージェント・LLM エージェント(agent-loop/llm)のフォルダを sys.path に足す。"""
import pathlib
import sys

NODE_DIRS = ("arena-interface", "game-battlecats", "game-battlecats/mock", "game-clash", "game-clash/mock", "agent-loop/mock", "agent-loop/llm", "play-console")


def find_root():
    """このファイルから上へたどり、ノードのフォルダをすべて持つ最初のフォルダをルートとする。"""
    here = pathlib.Path(__file__).resolve()
    for cand in here.parents:
        if all((cand / d).is_dir() for d in NODE_DIRS):
            return cand
    raise RuntimeError("リポジトリのルート(arena-interface・play-console などを含むフォルダ)が見つかりません")


def add_paths():
    """ノードのフォルダを sys.path の先頭に足す(すでにあるものは足さない)。ルートを返す。"""
    root = find_root()
    for d in NODE_DIRS:
        p = str(root / d)
        if p not in sys.path:
            sys.path.insert(0, p)
    return root
