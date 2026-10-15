"""Tournament: 対戦の計画の展開・上限の事前検査(・並行実行と試合ごとの記録)。

計画(5.1〜5.3, 9.1): 組 × シナリオ × シード × 陣営の位置2通り。pair_key は
「相手の版|シナリオ|シード|挑戦者の陣営」で、改善前後の比較の対応づけに使う。
空の一覧・未知の名前は計画の段階で ConfigError(5.5)。試合数の上限超過は LimitExceededError(7.2)。
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

from .builtin_bots import get_builtin
from .errors import ConfigError, LimitExceededError
from .games import get_game
from .settings import RunLimits, load_settings
from .types import BOT_KINDS, BotRef, MatchSpec

GamesFn = Callable[[str], Any]   # ゲーム名 → GameAdapter
_GAUNTLET_SPLITS = ("dev", "holdout", "free")


def default_games(game: str) -> Any:
    """設定のエンジンの割り当てからゲームの窓口を作る。"""
    return get_game(game, load_settings())


def _validate(game: str, bots: Sequence[BotRef], scenarios: Sequence[str], seeds: Sequence[int],
              games: Optional[GamesFn]) -> None:
    adapter = (games or default_games)(game)   # 未知のゲームは ConfigError(選べる値つき)
    if not scenarios:
        raise ConfigError("シナリオの一覧が空です。", f"選べるシナリオ: {', '.join(adapter.scenario_names())}")
    if not seeds:
        raise ConfigError("シードの一覧が空です。", "1つ以上の整数のシードを指定してください。")
    known = adapter.scenario_names()
    for scen in scenarios:
        if scen not in known:
            raise ConfigError(f"ゲーム {game} にシナリオ {scen!r} はありません。", f"選べるシナリオ: {', '.join(known)}")
    for seed in seeds:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ConfigError(f"シード {seed!r} が整数ではありません。", "シードは整数で指定してください。")
    for ref in bots:
        if not isinstance(ref, BotRef) or ref.kind not in BOT_KINDS:
            raise ConfigError(f"ボット {ref!r} の種類が分かりません。",
                              f"選べる種類: {', '.join(BOT_KINDS)}(例: builtin:rush@1 / script:my_bot@3)。")
        if ref.kind == "builtin":
            get_builtin(game, ref.name, ref.version)   # 未登録は選べる名前つきの ConfigError


def _spec(index: int, game: str, scenario: str, seed: int, challenger: BotRef, opponent: BotRef,
          challenger_seat: int, split: str, key_prefix: str = "") -> MatchSpec:
    seats = (challenger, opponent) if challenger_seat == 0 else (opponent, challenger)
    return MatchSpec(index, game, scenario, seed, seats, split,  # type: ignore[arg-type]
                     f"{key_prefix}{opponent}|{scenario}|{seed}|{challenger_seat}")


def plan_round_robin(game: str, bots: list[BotRef], scenarios: list[str], seeds: list[int],
                     games: Optional[GamesFn] = None) -> list[MatchSpec]:
    """参加ボットのすべての組 × シナリオ × シード × 両陣営(5.1, 5.3)。split は free。"""
    if len(bots) < 2:
        raise ConfigError(f"総当たりには2体以上のボットが必要です(指定は {len(bots)} 体)。",
                          "参加するボットの版を2つ以上指定してください。")
    dup = sorted({str(b) for b in bots if list(bots).count(b) > 1})
    if dup:
        raise ConfigError(f"同じボットの版が重複しています: {', '.join(dup)}。", "参加するボットの版は1回ずつ指定してください。")
    _validate(game, bots, scenarios, seeds, games)
    plan: list[MatchSpec] = []
    for i, a in enumerate(bots):
        for b in bots[i + 1:]:
            for scen in scenarios:
                for seed in seeds:
                    for seat in (0, 1):
                        # pair_key は先に挙げたボット(a)から見た「a|相手|シナリオ|シード|a の陣営」(計画内で一意)
                        plan.append(_spec(len(plan), game, scen, seed, a, b, seat, "free", key_prefix=f"{a}|"))
    return plan


def plan_gauntlet(game: str, challenger: BotRef, opponents: list[BotRef], scenarios: list[str], seeds: list[int],
                  split: str, games: Optional[GamesFn] = None, start_index: int = 0) -> list[MatchSpec]:
    """挑戦者 × 各相手 × シナリオ × シード × 両陣営(5.2, 5.3)。"""
    if split not in _GAUNTLET_SPLITS:
        raise ConfigError(f"試合の区分 {split!r} は分かりません。", f"選べる区分: {', '.join(_GAUNTLET_SPLITS)}")
    if not opponents:
        raise ConfigError("相手の一覧が空です。", "相手のボットの版を1つ以上指定してください(例: builtin:rush@1)。")
    _validate(game, [challenger, *opponents], scenarios, seeds, games)
    plan: list[MatchSpec] = []
    for opp in opponents:
        for scen in scenarios:
            for seed in seeds:
                for seat in (0, 1):
                    plan.append(_spec(start_index + len(plan), game, scen, seed, challenger, opp, seat, split))
    return plan


def plan_comparison(before: BotRef, after: BotRef, cs: Any, games: Optional[GamesFn] = None) -> list[MatchSpec]:
    """修正前と修正後に、同じ条件の組の開発用・未使用条件を同じ相手・シナリオ・シード・陣営で与える(9.1)。"""
    if before == after:
        raise ConfigError(f"修正前と修正後が同じ版 {before} です。", "比べる2つの異なる版を指定してください。")
    plan: list[MatchSpec] = []
    for split_name, part in (("dev", cs.dev), ("holdout", cs.holdout)):
        for bot in (before, after):
            plan += plan_gauntlet(cs.game, bot, list(part.opponents), list(part.scenarios), list(part.seeds),
                                  split_name, games, start_index=len(plan))
    return plan


def check_plan_size(plan: list[MatchSpec], limits: RunLimits) -> None:
    """上限の設定を検証し、計画の試合数が最大試合数を超えれば1試合も始めずに LimitExceededError(7.2)。"""
    limits.validate()
    if len(plan) > limits.max_matches:
        raise LimitExceededError.for_matches(len(plan), limits.max_matches)
