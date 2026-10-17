"""ベンチマークの設定(BenchConfig)の検証・相手の名前の解決・試合の計画の展開・上限の事前検査(要件 8.1–8.4, 8.6)。

誤りはすべて、選べる値を含む日本語の BenchConfigError で、試合を始める前に知らせる。
相手の名前は "builtin:<名前>"(runner の組み込みボット)または "preset:<名前>"(ゲームの既定のボット)。
"""
import dataclasses
import importlib
from dataclasses import dataclass
from typing import Any, Optional

from ..settings import LlmSettings

GAMES = ("battlecats", "clash")
SEATS = (0, 1)
DEFAULT_OPPONENTS = {"battlecats": ("preset:counter",), "clash": ("preset:balanced",)}
DEFAULT_MAX_MATCHES = 50
DEFAULT_MAX_SECONDS = 7200.0

_ENGINES = {"battlecats": "battlecats_engine", "clash": "clash_engine"}
_BOTS = {"battlecats": "battlecats_bots", "clash": "clash_bots"}


class BenchConfigError(ValueError):
    """ベンチマークの指定の誤り。日本語で、選べる値を含む。"""


@dataclass(frozen=True)
class BenchConfig:
    models: tuple
    game: str                          # "battlecats" | "clash"
    scenarios: tuple
    seeds: tuple
    opponents: tuple                   # "builtin:<名前>" | "preset:<名前>"
    settings: LlmSettings              # model は計画の各モデルで差し替える
    max_ticks: Optional[int] = None
    max_matches: int = DEFAULT_MAX_MATCHES
    max_seconds: float = DEFAULT_MAX_SECONDS


@dataclass(frozen=True)
class PlannedMatch:
    index: int
    model: str
    scenario: str
    seed: int
    opponent: str
    llm_seat: int                      # 0 | 1


def engine_module(game: str):
    """ゲームの本物のエンジンのモジュール。"""
    _check_game(game)
    return importlib.import_module(_ENGINES[game])


def bots_module(game: str):
    """ゲームの既定のボットのモジュール。"""
    _check_game(game)
    return importlib.import_module(_BOTS[game])


def _check_game(game) -> None:
    if game not in GAMES:
        raise BenchConfigError(f"ゲーム {game!r} はありません。選べるゲーム: {', '.join(GAMES)}")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def opponent_choices(game: str) -> list:
    """選べる相手の名前の一覧("builtin:..." と "preset:...")。"""
    from arena_runner.builtin_bots import builtin_names
    return ([f"builtin:{n}" for n in builtin_names(game)]
            + [f"preset:{n}" for n in bots_module(game).PRESETS])


def _opponent_factory(game: str, name):
    """相手の名前から (catalog, seed, seat) → ボット を作る関数を返す。名前の誤りは BenchConfigError。"""
    _check_game(game)
    kind, sep, rest = name.partition(":") if isinstance(name, str) else ("", "", "")
    if kind == "builtin" and sep:
        from arena_runner.builtin_bots import builtin_names, get_builtin
        if rest not in builtin_names(game):
            raise BenchConfigError(f"相手 {name!r} はありません。選べる組み込みボット: "
                                   f"{', '.join('builtin:' + n for n in builtin_names(game))}")
        entry = get_builtin(game, rest)
        return lambda catalog, seed, seat: entry.factory(seed, seat)
    if kind == "preset" and sep:
        bots = bots_module(game)
        if rest not in bots.PRESETS:
            raise BenchConfigError(f"相手 {name!r} はありません。選べる既定のボット: "
                                   f"{', '.join('preset:' + n for n in bots.PRESETS)}")
        return lambda catalog, seed, seat: bots.make_preset(rest, catalog)
    raise BenchConfigError(f"相手 {name!r} の書式が正しくありません。\"builtin:<名前>\"(runner の組み込みボット)"
                           f"または \"preset:<名前>\"(ゲームの既定のボット)で指定してください。"
                           f"選べる相手: {', '.join(opponent_choices(game))}")


def resolve_opponent(game: str, name: str, catalog: dict, seed: int, seat: int) -> Any:
    """相手の名前から、decide を持つボットを作る。"""
    return _opponent_factory(game, name)(catalog, seed, seat)


def make_scenario(game: str, name: str, seed: int, max_ticks: Optional[int]) -> Any:
    """シナリオの seed と(指定があれば)max_ticks だけを差し替えた複製。他の値は変えない(要件 8.6)。"""
    scenarios = engine_module(game).SCENARIOS
    if name not in scenarios:
        raise BenchConfigError(f"シナリオ {name!r} はありません。選べるシナリオ: {', '.join(scenarios)}")
    changes = {"seed": seed}
    if max_ticks is not None:
        changes["max_ticks"] = max_ticks
    return dataclasses.replace(scenarios[name], **changes)


def validate_config(cfg: BenchConfig) -> None:
    """設定を確かめる。誤りは選べる値・範囲を含む BenchConfigError(要件 8.3)。"""
    if not isinstance(cfg.settings, LlmSettings):
        raise BenchConfigError("判断の設定(settings)には LlmSettings を渡してください")
    _check_game(cfg.game)
    models = tuple(cfg.models or ())
    if not models:
        raise BenchConfigError("モデルの一覧が空です。1つ以上のモデル名(例: qwen3:4b)を指定してください")
    for m in models:
        if not isinstance(m, str) or not m.strip():
            raise BenchConfigError(f"モデル名 {m!r} は使えません。空白だけでないモデル名(例: qwen3:4b)を指定してください")
    dups = sorted({m for m in models if models.count(m) > 1})
    if dups:
        raise BenchConfigError(f"モデル名が重複しています: {', '.join(dups)}。同じモデルは1回だけ指定してください")
    scenarios = engine_module(cfg.game).SCENARIOS
    if not cfg.scenarios:
        raise BenchConfigError(f"シナリオの一覧が空です。選べるシナリオ: {', '.join(scenarios)}")
    for sc in cfg.scenarios:
        if sc not in scenarios:
            raise BenchConfigError(f"シナリオ {sc!r} はありません。選べるシナリオ: {', '.join(scenarios)}")
    if not cfg.seeds:
        raise BenchConfigError("シードの一覧が空です。1つ以上の整数(例: 1,2)を指定してください")
    for sd in cfg.seeds:
        if not _is_int(sd):
            raise BenchConfigError(f"シード {sd!r} は整数ではありません。シードには整数(例: 1,2)を指定してください")
    if not cfg.opponents:
        raise BenchConfigError(f"相手の一覧が空です。選べる相手: {', '.join(opponent_choices(cfg.game))}")
    for op in cfg.opponents:
        _opponent_factory(cfg.game, op)
    if cfg.max_ticks is not None and not (_is_int(cfg.max_ticks) and cfg.max_ticks >= 1):
        raise BenchConfigError(f"最大tick(max_ticks)の値 {cfg.max_ticks!r} は使えません。1 以上の整数にしてください")
    if not (_is_int(cfg.max_matches) and cfg.max_matches >= 1):
        raise BenchConfigError(f"試合数の上限(max_matches)の値 {cfg.max_matches!r} は使えません。1 以上の整数にしてください")
    if not (_is_number(cfg.max_seconds) and cfg.max_seconds > 0):
        raise BenchConfigError(f"時間の上限(max_seconds)の値 {cfg.max_seconds!r} は使えません。0 より大きい秒数にしてください")


def plan_matches(cfg: BenchConfig) -> list:
    """モデル → シナリオ → シード → 相手 → 陣営(0, 1)の順のすべての組(どのモデルにも同じ条件、要件 8.1)。"""
    planned = []
    for model in cfg.models:
        for scenario in cfg.scenarios:
            for seed in cfg.seeds:
                for opponent in cfg.opponents:
                    for seat in SEATS:
                        planned.append(PlannedMatch(len(planned), model, scenario, seed, opponent, seat))
    return planned


def check_limits(cfg: BenchConfig, planned: list) -> None:
    """計画の試合数が上限を超えたら、試合数と上限を含む BenchConfigError(要件 8.4)。"""
    if len(planned) > cfg.max_matches:
        raise BenchConfigError(f"計画の試合数 {len(planned)} が試合数の上限 {cfg.max_matches} を超えています。"
                               "モデル・シナリオ・シード・相手を減らすか、上限を上げてください")
