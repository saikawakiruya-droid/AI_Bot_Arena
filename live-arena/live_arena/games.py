"""ゲームごとの部品の登録表(LiveGame)。

play-console のゲーム定義(シナリオ・方針・カタログ・タイトル)と、各エンジンの段階実行の
試合オブジェクト(Match)を組にする。名前の誤りは play-console と同じ日本語のエラーにする。

エンジンはゲームごとに選べる(既定はモック)。にゃんこ型には本物のエンジン(battlecats_engine)があり、
方針はモックと同じ名前に既定のボット(battlecats_bots の PRESETS)を足したもの、既定の相手は counter。
"""
import dataclasses
from dataclasses import dataclass
from typing import Any, Callable

import battlecats_engine
import battlecats_mock
import clash_mock
from battlecats_bots import PRESETS, make_preset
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

DEFAULT_ENGINE = "mock"


def _preset_policy(name):
    return lambda sc, p: make_preset(name, battlecats_engine.catalog(sc)).decide


def _real_battlecats_spec():
    """本物のにゃんこ型の GameSpec(シナリオ・カタログ・対戦関数は battlecats_engine)。"""
    mock = GAMES["battlecats"]
    changes = dict(run_match=battlecats_engine.run_match, scenarios=battlecats_engine.SCENARIOS,
                   policies={**mock.policies, **{n: _preset_policy(n) for n in PRESETS}},
                   default_opponent="counter", catalog_fn=battlecats_engine.catalog)
    if "engine" in {f.name for f in dataclasses.fields(GameSpec)}:
        changes["engine"] = "real"
    return dataclasses.replace(mock, **changes)


# (ゲーム名, エンジン名) -> LiveGame。エンジンの並びは画面の選択肢の順
REAL_LIVE_GAMES = {"battlecats": LiveGame(spec=_real_battlecats_spec(),
                                          match_factory=_factory(battlecats_engine.Match))}
ENGINES = {name: ("mock", "real") if name in REAL_LIVE_GAMES else ("mock",) for name in LIVE_GAMES}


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
    return LIVE_GAMES[name] if engine == "mock" else REAL_LIVE_GAMES[name]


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
