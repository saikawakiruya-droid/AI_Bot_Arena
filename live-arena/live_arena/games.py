"""ゲームごとの部品の登録表(LiveGame)。

play-console のゲーム定義(シナリオ・方針・カタログ・タイトル)と、各エンジンの段階実行の
試合オブジェクト(Match)を組にする。名前の誤りは play-console と同じ日本語のエラーにする。
"""
from dataclasses import dataclass
from typing import Any, Callable

import battlecats_mock
import clash_mock
from play_console.games import GAMES, GameSpec, get_game

from .config import DEFAULT_SPEED, MODES, OPERATORS, SPEEDS

_MATCH_CLASSES = {"battlecats": battlecats_mock.Match, "clash": clash_mock.Match}


@dataclass(frozen=True)
class LiveGame:
    spec: GameSpec                                   # play_console.games の定義
    match_factory: Callable[[Any, bool], Any]        # (scenario, provenance) -> Match


def _factory(cls):
    def make(scenario, provenance):
        return cls(scenario, provenance=provenance)
    return make


LIVE_GAMES = {name: LiveGame(spec=GAMES[name], match_factory=_factory(cls))
              for name, cls in _MATCH_CLASSES.items()}


def get_live_game(name):
    """ゲーム名の部品の束を返す。無ければ play-console と同じ日本語の ValueError(選べる値つき)。"""
    if name not in LIVE_GAMES:
        get_game(name)  # play-console の日本語エラーを投げる
        raise ValueError(f"ゲーム「{name}」は Live Arena に登録されていません")
    return LIVE_GAMES[name]


def list_options():
    """画面の選択肢(JSON にできる辞書): ゲームごとのシナリオ・方針、速さ・判断モード・操作者。"""
    games = []
    for name, lg in LIVE_GAMES.items():
        spec = lg.spec
        games.append({
            "name": name, "title": spec.title,
            "scenarios": list(spec.scenarios), "default_scenario": spec.default_scenario,
            "policies": list(spec.policies), "default_policy": spec.default_opponent,
        })
    return {
        "games": games,
        "speeds": list(SPEEDS), "default_speed": DEFAULT_SPEED,
        "modes": list(MODES), "operators": list(OPERATORS),
    }
