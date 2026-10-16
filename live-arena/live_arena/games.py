"""ゲームごとの部品の登録表(LiveGame)。

play-console のゲーム定義(シナリオ・方針・カタログ・タイトル)と、各エンジンの段階実行の
試合オブジェクト(Match)を組にする。名前の誤りは play-console と同じ日本語のエラーにする。

エンジンはゲームごとに選べる(既定はモック)。選べるエンジンとエンジンごとのゲーム定義は
play-console(play_console.games の ENGINES・get_game)のものをそのまま使う。にゃんこ型の本物の
エンジン(battlecats_engine)の方針はモックと同じ名前に既定のボットを足したもの、既定の相手は counter。
クラクラ型の本物のエンジン(clash_engine)も同じく、既定のボット(clash_bots)を足し、既定の相手は balanced。
"""
from dataclasses import dataclass
from typing import Any, Callable

import battlecats_engine
import battlecats_mock
import clash_engine
import clash_mock
from play_console.games import ENGINES, GameSpec, get_game

from .config import DEFAULT_SPEED, MODES, OPERATORS, SPEEDS

# (ゲーム名, エンジン名) -> 段階実行の試合オブジェクトのクラス
_MATCH_CLASSES = {("battlecats", "mock"): battlecats_mock.Match,
                  ("clash", "mock"): clash_mock.Match,
                  ("battlecats", "real"): battlecats_engine.Match,
                  ("clash", "real"): clash_engine.Match}


@dataclass(frozen=True)
class LiveGame:
    spec: GameSpec                                   # play_console.games の定義
    match_factory: Callable[[Any, bool], Any]        # (scenario, provenance) -> Match


def _factory(cls):
    def make(scenario, provenance):
        return cls(scenario, provenance=provenance)
    return make


# (ゲーム名, エンジン名) -> LiveGame(エンジンの並びは play-console の ENGINES の順 = 画面の選択肢の順)
_LIVE = {key: LiveGame(spec=get_game(*key), match_factory=_factory(cls))
         for key, cls in _MATCH_CLASSES.items()}
LIVE_GAMES = {name: _LIVE[(name, "mock")] for name in ENGINES}

DEFAULT_ENGINE = "mock"


def get_live_game(name, engine=DEFAULT_ENGINE):
    """ゲーム名・エンジン名の部品の束を返す。無ければ日本語の ValueError(選べる値つき)。"""
    if name not in LIVE_GAMES:
        get_game(name)  # play-console の日本語エラーを投げる
        raise ValueError(f"ゲーム「{name}」は Live Arena に登録されていません")
    if engine is None:
        engine = DEFAULT_ENGINE
    if engine not in ENGINES[name]:
        raise ValueError(f"エンジン「{engine}」は {LIVE_GAMES[name].spec.title} にはありません。"
                         f"選べる値: {', '.join(ENGINES[name])}")
    return _LIVE[(name, engine)]


def list_options():
    """画面の選択肢(JSON にできる辞書): ゲームごとのシナリオ・方針・エンジン(とエンジンごとの方針)、速さ・判断モード・操作者。

    policies・default_policy・scenarios はモックのもの(従来どおり)。
    """
    games = []
    for name, lg in LIVE_GAMES.items():
        spec = lg.spec
        games.append({
            "name": name, "title": spec.title,
            "scenarios": list(spec.scenarios), "default_scenario": spec.default_scenario,
            "policies": list(spec.policies), "default_policy": spec.default_opponent,
            "engines": list(ENGINES[name]), "default_engine": DEFAULT_ENGINE,
            "policies_by_engine": {e: list(get_live_game(name, e).spec.policies) for e in ENGINES[name]},
            "default_policy_by_engine": {e: get_live_game(name, e).spec.default_opponent for e in ENGINES[name]},
        })
    return {
        "games": games,
        "speeds": list(SPEEDS), "default_speed": DEFAULT_SPEED,
        "modes": list(MODES), "operators": list(OPERATORS),
    }
