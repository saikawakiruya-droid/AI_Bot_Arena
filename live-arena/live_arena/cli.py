"""起動コマンド: 引数の解釈、サーバーの起動と日本語の起動表示。

- `python live-arena/live.py [--port 8780] [--out <dir>]`(または `python -m live_arena`)。
- 起動すると画面のアドレスと「認証はありません。このPCの中だけで使ってください」を表示する(11.2, 11.3)。
- ポートが使用中(OSError)なら日本語の理由を表示して終了コード 2(11.4)。
- 待ち受けは 127.0.0.1 だけ(11.1、server.py)。既定の保存先は `live-arena/runs/`。
"""
import argparse
import pathlib
import sys

from play_console.console_io import configure_stdio

from .server import create_server

DEFAULT_PORT = 8780
DEFAULT_OUT = pathlib.Path(__file__).resolve().parents[1] / "runs"


def _port(value):
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"ポート「{value}」は 0〜65535 の整数で指定してください") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"ポート「{value}」は 0〜65535 の整数で指定してください")
    return port


def build_parser():
    p = argparse.ArgumentParser(
        prog="live.py",
        description="Live Arena: 試合をブラウザで観戦・操作するローカル専用(127.0.0.1)のサーバー。認証はありません。")
    p.add_argument("--port", type=_port, default=DEFAULT_PORT, help=f"待ち受けポート(既定 {DEFAULT_PORT}、0 で空きポート)")
    p.add_argument("--out", default=None, help="試合ログ・リプレイの保存先(既定 live-arena/runs/)")
    return p


def main(argv=None, stdout=None, on_ready=None):
    """サーバーを起動して、止められるまで受け付ける。終了コードを返す。

    on_ready を渡すと、受け付けを別スレッドで始めて on_ready(server) を呼び、戻ったら止める(テスト用)。
    """
    configure_stdio()
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:  # --help・引数の誤り
        return e.code or 0
    out = stdout or sys.stdout
    out_dir = pathlib.Path(args.out) if args.out else DEFAULT_OUT
    try:
        server = create_server(out_dir, port=args.port)
    except OSError as e:
        print(f"ポート {args.port} は使用中か使えないため、起動できません。"
              f"ほかの Live Arena を止めるか、--port で別の番号を指定してください(詳細: {e.strerror or e})",
              file=out, flush=True)
        return 2
    print(f"Live Arena を起動しました。ブラウザで http://127.0.0.1:{server.port}/ を開いてください", file=out)
    print("認証はありません。このPCの中だけで使ってください(127.0.0.1 でだけ待ち受けます)", file=out)
    print(f"試合ログ・リプレイの保存先: {out_dir}", file=out)
    print("止めるには Ctrl+C を押してください", file=out, flush=True)
    try:
        if on_ready is None:
            server.serve_forever()
        else:
            server.start()
            on_ready(server)
    except KeyboardInterrupt:
        print("停止しました", file=out, flush=True)
    finally:
        server.close()
    return 0
