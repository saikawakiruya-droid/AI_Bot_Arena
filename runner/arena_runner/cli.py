"""ターミナルの操作(python runner/run.py <command>、12.1〜12.3)。

- check / register / versions / adopt(と後のタスクで足す総当たり・評価)
- 成功は要点を日本語で表示して終了コード0。RunnerError(引数の誤りを含む)は原因と次の操作を
  標準エラーに表示して2、想定外の例外は1
- runner はテストが偽の部品を差し込んだ窓口を渡すためのもの。コマンドの引数・設定ファイルから
  コンテナ実行の部品は選べない
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from typing import Any, Callable, NoReturn, Optional

from .errors import ConfigError, RunnerError
from .sandbox.policy import STATE_JA
from .sandbox.protocol import DockerState
from .settings import SandboxSettings

PROG = "python runner/run.py"
VERDICT_JA = {"adopt": "採用", "reject": "却下", "inconclusive": "判定不能"}


def use_utf8_output() -> None:
    """標準出力・標準エラーを UTF-8 にする(Windows の既定の文字コードで日本語が化けないように)。

    reconfigure を持たない出力先(テストが差し替えた StringIO など)は何もしない。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


class _Parser(argparse.ArgumentParser):
    """引数の誤りを日本語の ConfigError にする(argparse の既定は英語で終了コード2の SystemExit)。"""

    def error(self, message: str) -> NoReturn:
        raise ConfigError(f"コマンドの引数が正しくありません({message})。",
                          f"`{self.prog} --help` で使い方を確かめてください。")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog=PROG,
        description="対戦実行基盤(runner): AI生成ボットの隔離実行・総当たり対戦・評価と採用判定",
    )
    parser.add_argument("--data-dir", type=pathlib.Path, default=None,
                        help="保存先のフォルダ(既定: runner/data/)")
    sub = parser.add_subparsers(dest="command", metavar="<command>", parser_class=_Parser)

    sub.add_parser("check", help="Docker の状態と次の操作を表示する", prog=f"{PROG} check")

    p = sub.add_parser("register", help="AI生成スクリプトボットのソースを版として登録する", prog=f"{PROG} register")
    p.add_argument("bot", help="ボットの名前(英数字・_・-)")
    p.add_argument("file", type=pathlib.Path, help="Python のソースファイル")
    p.add_argument("--parent", type=int, default=None, help="元にした版の番号")
    p.add_argument("--note", default="", help="メモ")

    p = sub.add_parser("versions", help="版の一覧・採用中の版・評価と判定の履歴を表示する", prog=f"{PROG} versions")
    p.add_argument("bot", help="ボットの名前")

    p = sub.add_parser("adopt", help="採用と判定された版を採用中の版にする", prog=f"{PROG} adopt")
    p.add_argument("decision_id", type=int, help="判定の番号(versions の履歴に出る)")

    _add_run_commands(sub)
    return parser


def _add_run_commands(sub: Any) -> None:
    """総当たり・評価のコマンド(8.2 で足す)。"""
    return None


# ---- 各コマンド ----------------------------------------------------------------

def cmd_check(runner: Any, args: argparse.Namespace) -> int:
    status = runner.docker_status()
    image = getattr(getattr(runner, "sandbox", None), "image", SandboxSettings().image)
    print(f"Docker の状態: {STATE_JA.get(status.state, status.state.value)}")
    print(status.message_ja)
    if status.state is DockerState.AVAILABLE:
        print("AI生成スクリプトボットをコンテナの中で実行できます。")
        return 0
    print(f"次の操作: {status.hint_ja}")
    print("Docker の準備の手順:")
    print("  1. Docker Desktop を導入する(Windows では WSL2 バックエンドを使う設定にする)")
    print("  2. Docker Desktop を起動し、起動が終わるまで待つ")
    print(f"  3. 実行用イメージを取得する: docker pull {image}")
    print(f"  4. `{PROG} check` で「使用可能」と表示されることを確かめる")
    print("組み込みボットだけの対戦は Docker が無くても実行できます。")
    return 0


def cmd_register(runner: Any, args: argparse.Namespace) -> int:
    path: pathlib.Path = args.file
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"ソースファイル {path} を読めません({e.__class__.__name__})。",
                          "ファイルの場所と文字コード(UTF-8)を確かめてください。") from e
    known = {info.ref for info in runner.versions(args.bot)}
    ref = runner.register_script(args.bot, source, parent=args.parent, note=args.note)
    if ref in known:
        print(f"同じ内容の版がすでにあります: {ref}(新しい版は作っていません)")
    else:
        print(f"登録しました: {ref}")
    return 0


def cmd_versions(runner: Any, args: argparse.Namespace) -> int:
    infos = runner.versions(args.bot)
    if not infos:
        print(f"ボット {args.bot} の版は登録されていません。`{PROG} register {args.bot} <ファイル>` で登録できます。")
        return 0
    adopted = runner.adopted(args.bot)
    print(f"ボット {args.bot} の版: {len(infos)} 件(採用中: {adopted if adopted else 'なし'})")
    for info in infos:
        mark = "採用中" if info.adopted else "      "
        parent = f" 元: {info.parent}" if info.parent is not None else ""
        note = f" メモ: {info.note}" if info.note else ""
        print(f"  {mark} {info.ref}  {info.created_at}  指紋 {info.sha256[:12]}{parent}{note}")
    history = runner.history(args.bot)
    print(f"評価と判定の履歴: {len(history)} 件")
    for h in history:
        line = f"  評価 {h.evaluation_id}({h.kind} {h.game} 試合 {h.matches}"
        line += "、打ち切り)" if h.truncated else ")"
        if h.decision_id is not None:
            line += f" 判定 {h.decision_id}: {h.before} → {h.after} {VERDICT_JA.get(h.verdict, h.verdict)}"
            if h.adopted:
                line += "(採用済み)"
        print(line)
    return 0


def cmd_adopt(runner: Any, args: argparse.Namespace) -> int:
    ref = runner.adopt(args.decision_id)
    print(f"採用中の版を {ref} にしました(判定 {args.decision_id})。")
    return 0


COMMANDS: dict[str, Callable[[Any, argparse.Namespace], int]] = {
    "check": cmd_check,
    "register": cmd_register,
    "versions": cmd_versions,
    "adopt": cmd_adopt,
}


def _print_error(e: RunnerError) -> None:
    print(f"エラー: {e.message_ja}", file=sys.stderr)
    print(f"次の操作: {e.hint_ja or f'`{PROG} --help` で使い方を確かめてください。'}", file=sys.stderr)


def main(argv: Optional[list[str]] = None, runner: Any = None) -> int:
    """CLI の入口。終了コードを返す(成功0、拒否・引数の誤り2、想定外1)。"""
    use_utf8_output()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except RunnerError as e:
        _print_error(e)
        return 2
    except SystemExit as e:   # --help
        return e.code if isinstance(e.code, int) else 0
    if args.command is None:
        parser.print_help()
        return 0
    own = runner is None
    try:
        if own:
            from .service import ArenaRunner
            runner = ArenaRunner(data_dir=args.data_dir)
        return COMMANDS[args.command](runner, args)
    except RunnerError as e:
        _print_error(e)
        return 2
    except Exception as e:  # 想定外の例外
        print(f"エラー: 想定外の問題が起きました({e.__class__.__name__}: {e})。", file=sys.stderr)
        print("次の操作: 入力を確かめてもう一度実行し、続くようなら表示をそのまま開発者に伝えてください。", file=sys.stderr)
        return 1
    finally:
        if own and runner is not None:
            runner.close()
