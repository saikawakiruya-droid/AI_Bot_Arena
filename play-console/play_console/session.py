"""1試合の実行: 開始表示、run_match、最後の判断以降のイベント要約、結果表示、リプレイ保存。"""
from dataclasses import dataclass
from typing import Optional

from agent_mock import AgentMock

from .games import WAIT, get_game
from .human import HumanBot
from .inputs import AutopilotInput, ChainedInput, ConsoleInput, ScriptInput, script_end_notice
from .messages import describe_summary, summarize_events
from .render import SIDE_NAMES

SCRIPT_END_WAIT = "(入力スクリプトが終わりました。以降は待機で進めます)"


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


def _resolve(cfg):
    game = get_game(cfg.game)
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
    return [
        f"ゲーム: {game.title}({game.name})",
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
    for text in summarize_events(game.name, human.undelivered(result.events), cfg.side):
        screen.line("  " + text)
    screen.line("[試合結果]")
    for text in describe_summary(game.name, result.summary, cfg.side, result.stopped_by):
        screen.line(text)
    return 0
