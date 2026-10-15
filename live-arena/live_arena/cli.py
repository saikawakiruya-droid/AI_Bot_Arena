"""起動コマンド: 引数の解釈と起動表示。

現時点では引数の解釈だけを行う(サーバーの起動は後のタスクで足す)。
"""
import argparse
import sys

from play_console.console_io import configure_stdio

DEFAULT_PORT = 8780


def build_parser():
    p = argparse.ArgumentParser(
        prog="live.py",
        description="Live Arena: 試合をブラウザで観戦・操作するローカル専用(127.0.0.1)のサーバー。認証はありません。")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"待ち受けポート(既定 {DEFAULT_PORT}、0 で空きポート)")
    p.add_argument("--out", default=None, help="試合ログ・リプレイの保存先(既定 live-arena/runs/)")
    return p


def main(argv=None, stdout=None):
    """引数を解釈する。サーバーはまだ起動しない(終了コード 0)。"""
    configure_stdio()
    try:
        build_parser().parse_args(argv)
    except SystemExit as e:  # --help・引数の誤り
        return e.code or 0
    out = stdout or sys.stdout
    print("Live Arena: サーバーはまだ実装されていません。", file=out)
    return 0
