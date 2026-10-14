"""起動オプションの解釈と試合の起動。"""
import argparse
import sys

GAME_NAMES = ("battlecats", "clash")


def build_parser():
    p = argparse.ArgumentParser(
        prog="play.py",
        description="モックエンジンの試合を、人間がコンソールから1陣営ぶん操作する。")
    p.add_argument("game", help="遊ぶゲーム: " + " / ".join(GAME_NAMES))
    p.add_argument("--side", help="自分の陣営: 0=先手、1=後手(既定 0)")
    p.add_argument("--scenario", help="シナリオ名(既定 basic)")
    p.add_argument("--seed", type=int, help="乱数シード(既定はシナリオの値)")
    p.add_argument("--max-ticks", type=int, help="最大tick数(既定はシナリオの値)")
    p.add_argument("--opponent", help="相手の方針(既定: battlecats は threshold、clash は script)")
    p.add_argument("--script", metavar="FILE", help="入力スクリプト(疑似プレイ)")
    p.add_argument("--autopilot", metavar="NAME", help="自動操縦の方針(疑似プレイ)")
    p.add_argument("--transcript", metavar="FILE", help="プレイ記録の保存先")
    p.add_argument("--replay", metavar="FILE", help="リプレイの保存先")
    return p


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    build_parser().parse_args(argv)
    print("試合の実行はまだ実装されていません。", file=sys.stderr)
    return 1
