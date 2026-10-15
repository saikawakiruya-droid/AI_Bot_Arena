"""ターミナルの操作(python runner/run.py <command>)。サブコマンドは後のタスクで足す。"""
from __future__ import annotations

import argparse
import sys
from typing import Any


def use_utf8_output() -> None:
    """標準出力・標準エラーを UTF-8 にする(Windows の既定の文字コードで日本語が化けないように)。

    reconfigure を持たない出力先(テストが差し替えた StringIO など)は何もしない。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def build_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        prog="python runner/run.py",
        description="対戦実行基盤(runner): AI生成ボットの隔離実行・総当たり対戦・評価と採用判定",
    )


def main(argv: list[str] | None = None, runner: Any = None) -> int:
    """CLI の入口。終了コードを返す(現時点では引数を解釈するだけで何もしない)。"""
    use_utf8_output()
    build_parser().parse_args(argv)
    return 0
