"""1試合の実行: 開始表示、run_match、最後の判断以降のイベント要約、結果表示、リプレイ保存。"""
from dataclasses import dataclass
from typing import Optional

from agent_mock import AgentMock
from arena_interface.replay import write_jsonl

from .games import ENGINE_TITLES, WAIT, get_game
from .human import HumanBot
from .inputs import (AutopilotInput, ChainedInput, ConsoleInput, InputContext, InputEnded, ScriptInput,
                     script_end_notice)
from .messages import describe_summary, summarize_events
from .render import SIDE_NAMES

SCRIPT_END_WAIT = "(入力スクリプトが終わりました。以降は待機で進めます)"
REPLAY_PROMPT = "リプレイの保存先(空欄なら保存しない)> "


@dataclass
class SessionConfig:
    game: str
    side: int = 0
    scenario: Optional[str] = None      # None ならゲームの既定シナリオ
    seed: Optional[int] = None          # None ならシナリオの値
    max_ticks: Optional[int] = None     # None ならシナリオの値
    opponent: Optional[str] = None      # None ならゲームの既定の相手
    interactive: bool = True
    replay_path: Optional[str] = None
    engine: str = "mock"                # "mock" | "real"(本物はにゃんこ型だけ)


def _resolve(cfg):
    game = get_game(cfg.game, cfg.engine)
    scenario = game.make_scenario(cfg.scenario or game.default_scenario, cfg.seed, cfg.max_ticks)
    return game, scenario, cfg.opponent or game.default_opponent


def make_input(cfg, script_lines=None, autopilot=None, stream=None):
    """モードに合わせた入力源を作る。

    入力スクリプトも自動操縦もなければ対話(stream、既定は標準入力)。スクリプトが尽きたら
    通知を出して自動操縦(指定がなければ待機)に切り替える(8.4)。
    """
    if script_lines is None and autopilot is None:
        return ConsoleInput(stream)
    game, scenario, _ = _resolve(cfg)
    if autopilot is not None:
        auto = AutopilotInput(game.make_policy(autopilot, scenario, cfg.side), autopilot)
        notice = script_end_notice(autopilot)
    else:
        auto = AutopilotInput(lambda obs: dict(WAIT), "wait")
        notice = SCRIPT_END_WAIT
    if script_lines is None:
        return auto
    return ChainedInput([ScriptInput(script_lines), auto], [notice])


def _start_lines(game, scenario, cfg, opponent):
    # エンジンの行はモック以外のときだけ(モックの画面出力は従来どおり)
    engine = [] if game.engine == "mock" else [f"エンジン: {ENGINE_TITLES.get(game.engine, game.engine)}({game.engine})"]
    return [
        f"ゲーム: {game.title}({game.name})",
        *engine,
        f"あなたの陣営: {SIDE_NAMES[cfg.side]}({cfg.side})",
        f"相手の方針: {opponent}",
        f"シナリオ: {scenario.name}",
        f"乱数シード: {scenario.seed}",
        f"最大tick: {scenario.max_ticks}",
    ]


def run_session(cfg, inp, screen):
    """1試合を行い、結果を表示する。終了コード(0: 正常終了・投了、1: リプレイ保存の失敗)を返す。"""
    game, scenario, opponent = _resolve(cfg)
    cat = game.catalog(scenario)
    for text in _start_lines(game, scenario, cfg, opponent):
        screen.line(text)
    human = HumanBot(game, cat, cfg.side, inp, screen)
    bots = [None, None]
    bots[cfg.side] = human
    bots[1 - cfg.side] = AgentMock(game.make_policy(opponent, scenario, 1 - cfg.side))
    result = game.run_match(bots, scenario)
    screen.line("[最後の判断からの出来事]")
    for text in summarize_events(game.name, human.undelivered(result.events), cfg.side,
                                 stopped_by=result.stopped_by):
        screen.line("  " + text)
    screen.line("[試合結果]")
    for text in describe_summary(game.name, result.summary, cfg.side, result.stopped_by):
        screen.line(text)
    path = cfg.replay_path
    if path is None and cfg.interactive:
        path = _ask_replay_path(game.name, human.last_obs, inp, screen)
        if path is None:
            screen.line("リプレイは保存しませんでした。")
    if path is None:
        return 0
    return 0 if save_replay(result, path, screen) else 1


def _ask_replay_path(game, obs, inp, screen):
    """対話モードで保存先を尋ねる(7.4)。空欄・入力の終端なら None。"""
    try:
        answer = inp.read(REPLAY_PROMPT, InputContext(game, obs or {}, "replay"), screen)
    except InputEnded:
        return None
    return answer.strip() or None


def _reason(err):
    if isinstance(err, FileNotFoundError):
        return "保存先のフォルダがありません"
    if isinstance(err, IsADirectoryError):
        return "保存先がフォルダです(ファイル名を指定してください)"
    if isinstance(err, PermissionError):
        return "書き込む権限がありません(フォルダの場合はファイル名を指定してください)"
    return f"書き込めませんでした({err.strerror or err})"


def save_replay(result, path, screen):
    """リプレイ(契約の形式)を保存し、保存先を表示する。失敗したら理由を表示して False(7.3, 7.5)。"""
    try:
        write_jsonl(path, result.replay())
    except OSError as e:
        screen.line(f"リプレイを保存できませんでした({path}): {_reason(e)}")
        return False
    screen.line(f"リプレイを保存しました: {path}")
    return True
