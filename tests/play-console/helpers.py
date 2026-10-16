"""play-console のテスト共通部品: ノードのフォルダと play-console を sys.path に足す。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONSOLE_DIR = ROOT / "play-console"
NODE_DIRS = ("arena-interface", "game-battlecats", "game-battlecats/mock", "game-clash", "game-clash/mock",
             "agent-loop/mock")

for _p in (CONSOLE_DIR, *(ROOT / d for d in NODE_DIRS)):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
