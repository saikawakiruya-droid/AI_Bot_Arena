"""起動オプションの解釈と検証、モード(対話・疑似プレイ)の決定、試合の起動、終了コード。

終了コード: 0 正常終了・投了、1 リプレイ保存の失敗、2 起動時の指定の誤り、130 Ctrl+C による中断。
"""
import argparse
import sys

from .console_io import Screen, configure_stdio
from .games import GAMES, get_game
from .session import SessionConfig, make_input, run_session

SIDES = {"0": 0, "1": 1}
SIDE_CHOICES = "0(先手), 1(後手)"


class UsageError(Exception):
    """起動時の指定の誤り(日本語の説明)。"""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(f"起動オプションの誤り: {message}\n{self.format_usage().rstrip()}")


def build_parser():
    p = _Parser(
        prog="play.py",
        description="にゃんこ型・クラクラ型の試合(既定はモックエンジン、--engine real で本物のエンジン)を、人間がコンソールから1陣営ぶん操作する。"
                    "--script か --autopilot を指定すると疑似プレイ(入力待ちなし)、なければ対話モード。")
    p.add_argument("game", nargs="?", help="遊ぶゲーム: " + " / ".join(GAMES))
    p.add_argument("--engine", default="mock",
                   help="エンジン: mock=モック、real=本物(既定 mock)")
    p.add_argument("--side", default="0", help="自分の陣営: 0=先手、1=後手(既定 0)")
    p.add_argument("--scenario", help="シナリオ名(既定 basic)")
    p.add_argument("--seed", help="乱数シード(既定はシナリオの値)")
    p.add_argument("--max-ticks", help="最大tick数(既定はシナリオの値)")
    p.add_argument("--opponent", help="相手の方針(既定: battlecats は threshold(--engine real では counter)、"
                                      "clash は script(--engine real では balanced))")
    p.add_argument("--script", metavar="FILE", help="入力スクリプト(1行に1入力、UTF-8)。疑似プレイになる")
    p.add_argument("--autopilot", metavar="NAME", help="自動操縦の方針。疑似プレイになる(スクリプトの後に使う)")
    p.add_argument("--transcript", metavar="FILE", help="プレイ記録(画面出力と同じ内容、UTF-8)の保存先")
    p.add_argument("--replay", metavar="FILE", help="リプレイ(JSONL)の保存先")
    return p


def _int(text, label, minimum=None):
    if text is None:
        return None
    try:
        value = int(text)
    except ValueError:
        raise UsageError(f"{label}「{text}」は整数で指定してください") from None
    if minimum is not None and value < minimum:
        raise UsageError(f"{label}「{text}」は{minimum}以上の整数で指定してください")
    return value


def _check_policy(game, name):
    if name is not None and name not in game.policies:
        raise UsageError(f"方針「{name}」はありません。選べる値: {', '.join(game.policies)}")


def _read_script(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        raise UsageError(f"入力スクリプト「{path}」を読めません({type(e).__name__})") from None


def parse_config(argv):
    """引数を検証して (SessionConfig, スクリプトの行 or None, 自動操縦 or None, args) を返す。誤りは UsageError。"""
    args = build_parser().parse_args(argv)
    if args.game is None:
        raise UsageError(f"ゲームを指定してください。選べる値: {', '.join(GAMES)}")
    try:
        game = get_game(args.game, args.engine)
        if args.scenario is not None:
            game.make_scenario(args.scenario)
    except ValueError as e:
        raise UsageError(str(e)) from None
    if args.side not in SIDES:
        raise UsageError(f"陣営「{args.side}」はありません。選べる値: {SIDE_CHOICES}")
    _check_policy(game, args.opponent)
    _check_policy(game, args.autopilot)
    seed = _int(args.seed, "乱数シード")
    max_ticks = _int(args.max_ticks, "最大tick", minimum=1)
    lines = _read_script(args.script) if args.script is not None else None
    interactive = lines is None and args.autopilot is None
    cfg = SessionConfig(game=game.name, engine=game.engine, side=SIDES[args.side], scenario=args.scenario, seed=seed,
                        max_ticks=max_ticks, opponent=args.opponent, interactive=interactive,
                        replay_path=args.replay)
    return cfg, lines, args.autopilot, args


def main(argv=None, stdin=None, stdout=None, stderr=None):
    configure_stdio()
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    try:
        cfg, lines, autopilot, args = parse_config(argv)
    except UsageError as e:
        stderr.write(f"{e}\n")
        return 2
    except SystemExit as e:  # --help
        return e.code or 0
    record = None
    if args.transcript is not None:
        try:
            record = open(args.transcript, "w", encoding="utf-8", newline="\n")
        except OSError as e:
            stderr.write(f"プレイ記録「{args.transcript}」を作れません({type(e).__name__})\n")
            return 2
    try:
        inp = make_input(cfg, script_lines=lines, autopilot=autopilot, stream=stdin)
        return run_session(cfg, inp, Screen(stdout, record))
    except KeyboardInterrupt:  # Ctrl+C: トレースバックを出さずに終える
        stderr.write("中断しました。\n")
        return 130
    finally:
        if record is not None:
            record.close()
