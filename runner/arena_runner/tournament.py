"""Tournament: 対戦の計画の展開・上限の事前検査(・並行実行と試合ごとの記録)。

計画(5.1〜5.3, 9.1): 組 × シナリオ × シード × 陣営の位置2通り。pair_key は
「相手の版|シナリオ|シード|挑戦者の陣営」で、改善前後の比較の対応づけに使う。
空の一覧・未知の名前は計画の段階で ConfigError(5.5)。試合数の上限超過は LimitExceededError(7.2)。

1試合(2.6, 2.7, 5.7, 6.4, 11.2, 11.3): 両陣営のボットを BotFactory で作り(script は陣営ごとに新しいコンテナ)、
SeatRecorder で包んでエンジンで対戦させ、finally で両方を閉じる。リプレイの検証に失敗した・エンジンが
例外を出した試合は engine_error を入れた記録にする。holdout はリプレイを書かず、記録にも詳細を含めない。

計画の実行(5.6, 7.3, 11.1): 同時に進めるのは parallelism 件まで。試合を始める前ごとに経過時間を確かめ、
最大の実行時間を超えていれば新しい試合を始めず truncated=True。記録は index 順に並べる。
"""
from __future__ import annotations

import logging
import pathlib
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from collections.abc import Callable, Sequence
from typing import Any, Optional

from arena_interface.replay import write_jsonl
from arena_interface.validate import validate_replay

from .builtin_bots import get_builtin
from .errors import ConfigError, LimitExceededError
from .games import get_game
from .recorder import SeatRecorder
from .settings import RunLimits, load_settings
from .types import BOT_KINDS, BotRef, MatchRecord, MatchSpec, SeatStats, TournamentResult

logger = logging.getLogger("arena_runner")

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


def _close_all(bots: list[Any]) -> None:
    for bot in bots:
        try:
            bot.close()
        except Exception as e:  # 1つの後片付けの失敗で他を閉じ損ねない
            logger.warning("ボットの後片付けに失敗しました(%s)。", e)


def run_match_spec(spec: MatchSpec, factory: Any, games: GamesFn, replay_dir: Optional[pathlib.Path]) -> MatchRecord:
    """1試合を行い MatchRecord を返す。dev / free のリプレイは replay_dir/<index>.jsonl に契約の形式で保存する。"""
    adapter = games(spec.game)
    scenario = adapter.scenario(spec.scenario, spec.seed)
    fingerprint = adapter.rules_fingerprint(spec.scenario)
    bots: list[Any] = []
    try:
        for seat, ref in enumerate(spec.seats):
            bots.append(factory.create(ref, spec.game, spec.seed, seat))
        recorders = (SeatRecorder(bots[0]), SeatRecorder(bots[1]))
        logger.info("試合 %d を始めます(%s %s seed=%d %s vs %s)。", spec.index, spec.game, spec.scenario,
                    spec.seed, spec.seats[0], spec.seats[1])
        try:
            result = adapter.run(recorders, scenario)
        except Exception as e:  # エンジンの異常はその試合だけの記録にする
            logger.warning("試合 %d でエンジンが異常終了しました(%s)。", spec.index, e)
            return _record(spec, recorders, None, fingerprint, None, f"エンジンが異常終了しました: {e}")
    finally:
        _close_all(bots)

    summary = result.summary
    try:
        lines = result.replay()
        errors = validate_replay(lines)
    except Exception as e:
        lines, errors = None, [str(e)]
    if errors:
        detail = "; ".join(str(x) for x in errors[:5])
        logger.warning("試合 %d のリプレイが検証を通りません(%s)。", spec.index, detail)
        return _record(spec, recorders, summary, fingerprint, None, f"リプレイの検証に失敗しました: {detail}")

    replay_path: Optional[str] = None
    if spec.split != "holdout" and replay_dir is not None:
        path = pathlib.Path(replay_dir) / f"{spec.index}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        write_jsonl(path, lines)
        replay_path = str(path)
    return _record(spec, recorders, summary, fingerprint, replay_path, None)


def _record(spec: MatchSpec, recorders: tuple[SeatRecorder, SeatRecorder], summary: Optional[dict],
            fingerprint: str, replay_path: Optional[str], engine_error: Optional[str]) -> MatchRecord:
    dealt = list((summary or {}).get("damage_dealt") or [0, 0])
    seats: tuple[SeatStats, SeatStats] = (recorders[0].stats(int(dealt[0]), int(dealt[1])),
                                          recorders[1].stats(int(dealt[1]), int(dealt[0])))
    winner = (summary or {}).get("winner")
    ticks = int((summary or {}).get("ticks") or 0)
    return MatchRecord(spec, winner, ticks, seats, fingerprint, replay_path, engine_error)


def run_plan(plan: list[MatchSpec], factory: Any, games: GamesFn, limits: RunLimits,
             replay_dir: Optional[pathlib.Path], clock: Callable[[], float] = time.monotonic) -> TournamentResult:
    """計画を実行する。上限の検査は呼び出し側が check_plan_size で1試合目の前に済ませておく。"""
    limits.validate()
    load = getattr(factory, "load_sources", None)
    if load is not None:   # 保存先は呼び出し側のスレッドからだけ読む
        load({ref for spec in plan for ref in spec.seats})
    start = clock()
    records: list[MatchRecord] = []
    truncated = False
    pending = list(plan)
    in_flight: set[Future] = set()
    with ThreadPoolExecutor(max_workers=int(limits.parallelism), thread_name_prefix="arena-match") as pool:
        try:
            while pending or in_flight:
                while pending and not truncated and len(in_flight) < limits.parallelism:
                    if clock() - start > limits.max_wall_seconds:
                        truncated = True
                        logger.warning("最大の実行時間 %s 秒を超えたため、残り %d 試合を始めずに打ち切ります。",
                                       limits.max_wall_seconds, len(pending))
                        break
                    in_flight.add(pool.submit(run_match_spec, pending.pop(0), factory, games, replay_dir))
                if truncated:
                    pending.clear()
                if not in_flight:
                    break
                done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
                for fut in done:
                    records.append(fut.result())
        finally:
            for fut in in_flight:   # 例外で抜けるときも、始めた試合の終わり(コンテナの片付け)を待つ
                fut.cancel()
    records.sort(key=lambda r: r.spec.index)
    return TournamentResult(records, truncated, clock() - start)
