from .viewer import play
import argparse

ap = argparse.ArgumentParser(description="リプレイ(JSONL)をASCIIで再生するモック")
ap.add_argument("replay")
ap.add_argument("--every", type=int, default=5)
a = ap.parse_args()
play(a.replay, every=a.every)
