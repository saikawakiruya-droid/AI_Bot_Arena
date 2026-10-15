"""ArenaRunner: 登録・対戦・評価・採用の窓口(改善ループと CLI が使う Python API)。

- 保存先は data_dir(既定は runner/data/)の SQLite とリプレイ。保存先は最初に使うときに開く
- コンテナ実行の部品(backend)は、このコンストラクタからだけ差し替えられる(既定は DockerBackend)
- 対戦・評価の事前検査(名前・条件の組・Docker・上限)はすべて1試合目の前に行い、拒否なら何も保存しない
- 未使用条件(holdout)の試合は、報告に集計の数値だけを入れる(記録・リプレイを渡さない、6.4)
"""
from __future__ import annotations

import dataclasses
import logging
import pathlib
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from . import builtin_bots
from .conditions import ConditionSet, default_condition_path, load_condition_set
from .errors import ConfigError
from .evaluator import DecisionRule, Evaluator
from .games import GameAdapter, get_game
from .metrics import BotMetrics, PairedDiff, challenger_summary, summarize
from .sandbox.policy import BotFactory
from .sandbox.protocol import ContainerBackend, DockerStatus
from .settings import RunLimits, SandboxSettings, Settings, load_settings
from .store import EvaluationRow, EvaluationSummary, Store, VersionInfo
from .tournament import check_plan_size, plan_comparison, plan_round_robin, run_plan
from .types import BotRef, MatchRecord, MatchSpec, TournamentResult

logger = logging.getLogger("arena_runner")

DEFAULT_DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / "data"
STORE_FILE = "runner.sqlite3"
REPLAY_DIR = "replays"


@dataclass(frozen=True)
class TournamentReport:
    """総当たりの結果。metrics は版の表記→全体の指標。"""

    evaluation_id: int
    game: str
    bots: list[BotRef]
    matches: int
    truncated: bool
    elapsed_s: float
    metrics: dict[str, BotMetrics]
    records: list[MatchRecord]
    replay_paths: list[str]
    engine_errors: list[str]
    fingerprints: dict[str, str]


@dataclass(frozen=True)
class EvaluationReport:
    """改善前後の評価の結果。未使用条件は集計の数値(holdout, holdout_metrics)だけを持つ(6.4)。"""

    evaluation_id: int
    decision_id: int
    game: str
    condition_set_id: str
    before: BotRef
    after: BotRef
    verdict: str
    reasons_ja: list[str]
    rule: DecisionRule
    dev: Optional[PairedDiff]
    holdout: Optional[PairedDiff]
    dev_metrics: dict[str, BotMetrics]        # "before" / "after"
    holdout_metrics: dict[str, BotMetrics]    # "before" / "after"(集計の数値だけ)
    matches: int
    truncated: bool
    elapsed_s: float
    dev_records: list[MatchRecord]            # 開発用の試合の記録(リプレイの場所つき)
    replay_paths: list[str]
    engine_errors: list[str]
    fingerprints: dict[str, str]
    holdout_usage: int                        # この評価を含む、同じ条件の組の未使用条件の利用回数
    warnings_ja: list[str] = field(default_factory=list)


def _engine_errors(records: list[MatchRecord]) -> list[str]:
    """エンジンの異常の一覧。未使用条件の試合は条件(シードなど)を出さない(6.4)。"""
    out = []
    for r in records:
        if r.engine_error is None:
            continue
        s = r.spec
        if s.split == "holdout":
            where = "未使用条件の試合"
        else:
            where = f"試合 {s.index}({s.scenario} seed={s.seed} {s.seats[0]} vs {s.seats[1]})"
        out.append(f"{where}: {r.engine_error}")
    return out


class ArenaRunner:
    def __init__(self, data_dir: Optional[pathlib.Path] = None, limits: RunLimits = RunLimits(),
                 sandbox: SandboxSettings = SandboxSettings(), backend: Optional[ContainerBackend] = None,
                 settings: Optional[Settings] = None) -> None:
        self.data_dir = pathlib.Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
        self.limits = limits
        self.sandbox = sandbox
        self.settings = settings if settings is not None else load_settings()
        if backend is None:
            from .sandbox.docker_backend import DockerBackend
            backend = DockerBackend(sandbox)
        self.backend: ContainerBackend = backend
        self._store: Optional[Store] = None

    # --- 開閉 ---
    @property
    def store(self) -> Store:
        if self._store is None:
            self._store = Store(self.data_dir / STORE_FILE, max_source_bytes=self.sandbox.max_source_bytes)
        return self._store

    def close(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None

    def __enter__(self) -> "ArenaRunner":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def games(self, game: str) -> GameAdapter:
        """ゲーム名→エンジンの窓口(設定の割り当てを使う)。"""
        return get_game(game, self.settings)

    # --- 状態 ---
    def docker_status(self) -> DockerStatus:
        return self.backend.check()

    # --- 版 ---
    def register_script(self, bot: str, source: str, parent: Optional[int] = None, note: str = "") -> BotRef:
        """AI生成スクリプトのソースを登録する。同じ内容は既存の版を返す(10.1, 10.2)。"""
        ref, _created = self.store.register_version(bot, source, parent, note)
        return ref

    def register_builtin(self, game: str, name: str, version: int, factory: Callable[[int, int], Any]) -> BotRef:
        """呼び出し側のコードとして信頼されるボットを組み込みボットとして追加する(同じプロセスで動く)。"""
        return builtin_bots.register_builtin(game, name, version, factory)

    def versions(self, bot: str) -> list[VersionInfo]:
        return self.store.list_versions(bot)

    def adopted(self, bot: str) -> Optional[BotRef]:
        return self.store.adopted(bot)

    def history(self, bot: str) -> list[EvaluationSummary]:
        return self.store.history(bot)

    # --- 対戦・評価 ---
    def _execute(self, plan: list[MatchSpec], refs: set[BotRef], game: str) -> TournamentResult:
        """事前検査(名前・Docker・上限)→ 残骸の掃除 → 実行 → 掃除。拒否なら1試合も始めず何も保存しない。"""
        factory = BotFactory(self.store, self.backend, self.limits, self.sandbox)
        factory.preflight(sorted(refs, key=str), game)
        check_plan_size(plan, self.limits)
        uses_containers = any(r.kind == "script" for r in refs)
        replay_dir = self.data_dir / REPLAY_DIR / factory.label
        if uses_containers:   # 事前検査を通った = Docker が使える
            self.backend.cleanup_stale()
        try:
            return run_plan(plan, factory, self.games, self.limits, replay_dir)
        finally:
            if uses_containers:
                self.backend.cleanup_stale(factory.label)

    def _fingerprints(self, game: str, plan: list[MatchSpec]) -> dict[str, str]:
        adapter = self.games(game)
        return {scen: adapter.rules_fingerprint(scen) for scen in sorted({s.scenario for s in plan})}

    def tournament(self, game: str, bots: list[BotRef], scenarios: list[str], seeds: list[int]) -> TournamentReport:
        """参加ボットの総当たり(すべての組 × シナリオ × シード × 両陣営)を行い、保存して報告を返す。"""
        bots = list(bots)
        plan = plan_round_robin(game, bots, list(scenarios), list(seeds), games=self.games)
        result = self._execute(plan, set(bots), game)
        fingerprints = self._fingerprints(game, plan)
        row = EvaluationRow(kind="tournament", game=game, condition_set_id=None, uses_holdout=False,
                            limits=dataclasses.asdict(self.limits), fingerprints=fingerprints,
                            truncated=result.truncated)
        eid = self.store.save_evaluation(row, result.records, None)
        return TournamentReport(
            evaluation_id=eid, game=game, bots=bots, matches=len(result.records), truncated=result.truncated,
            elapsed_s=result.elapsed_s, metrics={str(b): summarize(result.records, b)["all"] for b in bots},
            records=list(result.records), replay_paths=[r.replay_path for r in result.records if r.replay_path],
            engine_errors=_engine_errors(result.records), fingerprints=fingerprints)

    def load_conditions(self, game: str, conditions: str | pathlib.Path | None = None) -> ConditionSet:
        """条件の組を読む(省略時は同梱の runner/conditions/<game>.json)。別のゲームの組は ConfigError。"""
        self.games(game)   # 未知のゲームは選べる値つきの ConfigError
        path = pathlib.Path(conditions) if conditions is not None else default_condition_path(game)
        cs = load_condition_set(
            path, self.store, scenarios_of=lambda g: self.games(g).scenario_names(),
            builtins_of=lambda g: {n: builtin_bots.get_builtin(g, n).version for n in builtin_bots.builtin_names(g)})
        if cs.game != game:
            raise ConfigError(f"条件の組 {path.name} はゲーム {cs.game} のもので、{game} には使えません。",
                              f"ゲーム {game} の条件の組を指定してください(例: runner/conditions/{game}.json)。")
        return cs

    def evaluate(self, game: str, after: BotRef, before: Optional[BotRef] = None,
                 conditions: str | pathlib.Path | None = None,
                 rule: DecisionRule = DecisionRule()) -> EvaluationReport:
        """修正前と修正後を同じ条件の組で比べて判定し、評価・試合・判定を保存して報告を返す(9.1〜9.7)。

        before を省くと採用中の版を使う(無ければ ConfigError)。
        """
        if before is None:
            before = self.store.adopted(after.name) if after.kind == "script" else None
            if before is None:
                raise ConfigError(f"ボット {after.name} には採用中の版がありません(修正前の版が決まりません)。",
                                  "修正前の版を指定する(CLI では --before)か、先に採用の記録(adopt)を行ってください。")
        cs = self.load_conditions(game, conditions)
        plan = plan_comparison(before, after, cs, games=self.games)
        refs = {before, after, *cs.dev.opponents, *cs.holdout.opponents}
        result = self._execute(plan, refs, game)
        records = result.records
        decision = Evaluator().decide(records, before, after, result.truncated, rule)
        fingerprints = self._fingerprints(game, plan)
        row = EvaluationRow(kind="compare", game=game, condition_set_id=cs.id, uses_holdout=True,
                            limits=dataclasses.asdict(self.limits), fingerprints=fingerprints,
                            truncated=result.truncated, before=before, after=after)
        eid = self.store.save_evaluation(row, records, decision)
        did = self.store.decision_id(eid)
        usage = self.store.holdout_usage_count(cs.id)
        warnings = []
        if usage > cs.holdout_reuse_warn:
            warnings.append(f"未使用条件(条件の組 {cs.id})を使った評価が {usage} 回になり、"
                            f"決めた回数 {cs.holdout_reuse_warn} を超えました。未使用条件への過学習を防ぐため、"
                            "未使用条件の入れ替え(シードの更新と条件の組の id の変更)を勧めます。")
            logger.warning(warnings[-1])
        dev = [r for r in records if r.spec.split == "dev"]
        holdout = [r for r in records if r.spec.split == "holdout"]
        return EvaluationReport(
            evaluation_id=eid, decision_id=did, game=game, condition_set_id=cs.id, before=before, after=after,
            verdict=decision.verdict, reasons_ja=list(decision.reasons_ja), rule=rule, dev=decision.dev,
            holdout=decision.holdout,
            dev_metrics={"before": challenger_summary(dev, before), "after": challenger_summary(dev, after)},
            holdout_metrics={"before": challenger_summary(holdout, before), "after": challenger_summary(holdout, after)},
            matches=len(records), truncated=result.truncated, elapsed_s=result.elapsed_s, dev_records=dev,
            replay_paths=[r.replay_path for r in dev if r.replay_path], engine_errors=_engine_errors(records),
            fingerprints=fingerprints, holdout_usage=usage, warnings_ja=warnings)

    def adopt(self, decision_id: int) -> BotRef:
        """採用と判定された判定の修正後の版を、採用中の版にする(10.3)。それ以外は ConfigError。"""
        info = self.store.get_decision(decision_id)
        if info.after.kind != "script":
            raise ConfigError(f"判定 {decision_id} の修正後の版 {info.after} は組み込みボットなので採用できません。",
                              "採用の記録は登録済みの AI生成スクリプトの版にだけ行えます。")
        self.store.adopt(info.after, decision_id)
        return info.after
