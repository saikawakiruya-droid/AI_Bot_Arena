"""ベンチマークの実行: 事前の確認・モデルの読み込み・試合の順次実行・時間の上限と中断(要件 4.2, 4.3, 8.5, 8.7, 8.8, 9.6)。

- 事前の確認(preflight)でサーバーと全モデルの有無を確かめる。失敗は試合の前に OllamaError(日本語)。
- モデルが変わるたびに、最初の判断と同じ形の問い合わせを load_timeout_s で1回行う(warm_up)。
  この問い合わせはボットを通さないので、判断の記録と集計には入らない。
- 各試合の前に経過時間を確かめ、上限を超えていれば残りを始めず status="truncated"。
- 利用者の中断(KeyboardInterrupt)はそれまでの結果を status="interrupted" で返す。
- エンジンの例外の試合は llm_result="error" として残し、次の試合を続ける。
- 事前の確認の後でモデルの読み込み(warm_up)に失敗したら、そのモデルの試合を飛ばして load_failures に
  理由(日本語)を残し、残りのモデルを続ける。結果は「一部のみ」として保存され、CLI は終了コード 3 で終わる。
"""
import dataclasses
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from ..bot import LlmBot
from ..ollama_client import OllamaClient, OllamaError
from ..prompts import PromptContext, build_messages, build_system, build_user
from ..schemas import action_schema
from .plan import BenchConfig, PlannedMatch, engine_module, make_scenario, plan_matches, resolve_opponent

ERROR_MAX = 200
STATUSES = ("completed", "truncated", "interrupted")


@dataclass
class MatchOutcome:
    planned: PlannedMatch
    winner: Optional[int]              # エンジンのサマリーの winner(引き分け・エラーは None)
    llm_result: str                    # "win" | "loss" | "draw" | "error"(LLM 側から見た結果)
    ticks: Optional[int]
    end_reason: Optional[str]
    wall_s: float
    decisions: list = field(default_factory=list)   # DecisionRecord の列
    error: Optional[str] = None        # エンジンの例外(型名と200文字まで)


@dataclass
class BenchResult:
    config: BenchConfig
    server_version: str
    planned: int
    outcomes: list
    status: str                        # STATUSES のいずれか
    started_at: str                    # ISO 8601
    finished_at: str
    warmup: dict                       # モデル → {"wall_ms", "load_ms"}(集計に含めない)
    load_failures: dict = field(default_factory=dict)   # 読み込みに失敗したモデル → 理由(日本語)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def llm_result_of(winner: Optional[int], seat: int) -> str:
    """エンジンの winner と LLM の席から、LLM 側から見た勝ち・負け・引き分け。"""
    if winner is None:
        return "draw"
    return "win" if winner == seat else "loss"


def _settings_for(cfg: BenchConfig, model: str):
    return dataclasses.replace(cfg.settings, model=model)


def preflight(cfg: BenchConfig, client: OllamaClient) -> str:
    """サーバーと全モデルの有無を確かめ、サーバーの版を返す。失敗は OllamaError(起動・取得の案内つき)。"""
    return client.ensure_ready(list(cfg.models))


def warm_up(model: str, cfg: BenchConfig, client: OllamaClient, scenario: Optional[str] = None) -> dict:
    """最初の判断と同じ形の問い合わせを load_timeout_s で1回行い、{"wall_ms", "load_ms"} を返す。

    思考の指定をサーバーが拒んだら、--think の案内を足した OllamaError を出す。
    """
    s = _settings_for(cfg, model)
    sc = make_scenario(cfg.game, scenario or cfg.scenarios[0], cfg.seeds[0], cfg.max_ticks)
    engine = engine_module(cfg.game)
    catalog = engine.catalog(sc)
    obs = engine.Match(sc).observe(0)
    messages = build_messages(build_system(cfg.game, catalog, 0, s.with_reason),
                              build_user(cfg.game, obs, PromptContext(max_ticks=catalog.get("max_ticks"))))
    options = {"temperature": s.temperature, "num_predict": s.resolved_max_tokens(), "num_ctx": s.num_ctx}
    try:
        result = client.chat(model, messages, action_schema(cfg.game, s.with_reason), think=s.think,
                             options=options, keep_alive=s.keep_alive, timeout_s=s.load_timeout_s)
    except OllamaError as e:
        if s.think is not None and e.kind == "server_error" and (e.status == 400 or "think" in e.detail.lower()):
            mode = "on" if s.think else "off"
            raise OllamaError(e.kind, f"{e}。モデル {model} は思考モードの指定(--think {mode})に対応していない"
                                      "可能性があります。--think default(指定を送らない)を試してください",
                              status=e.status, detail=e.detail) from None
        raise
    return {"wall_ms": result.wall_ms, "load_ms": result.load_ms}


def run_match(pm: PlannedMatch, cfg: BenchConfig, client: OllamaClient) -> MatchOutcome:
    """計画の1試合を行う。エンジンの例外は捕まえて llm_result="error" にする(要件 9.6)。"""
    engine = engine_module(cfg.game)
    scenario = make_scenario(cfg.game, pm.scenario, pm.seed, cfg.max_ticks)
    catalog = engine.catalog(scenario)
    bot = LlmBot(cfg.game, catalog, _settings_for(cfg, pm.model), player=pm.llm_seat, client=client,
                 on_failure="wait")
    start = time.monotonic()
    try:
        opponent = resolve_opponent(cfg.game, pm.opponent, catalog, pm.seed, 1 - pm.llm_seat)
        bots = (bot, opponent) if pm.llm_seat == 0 else (opponent, bot)
        summary = engine.run_match(bots, scenario).summary
    except Exception as e:  # noqa: BLE001  エンジン・相手の例外はその試合のエラーとして残す
        return MatchOutcome(pm, None, "error", None, None, time.monotonic() - start, list(bot.decisions),
                            f"{type(e).__name__}: {e}"[:ERROR_MAX])
    winner = summary.get("winner")
    return MatchOutcome(pm, winner, llm_result_of(winner, pm.llm_seat), summary.get("ticks"),
                        summary.get("end_reason"), time.monotonic() - start, list(bot.decisions))


def run_benchmark(cfg: BenchConfig, client: OllamaClient, *, clock: Callable[[], float] = time.monotonic,
                  on_progress: Optional[Callable[[MatchOutcome, int, int], None]] = None) -> BenchResult:
    """計画の順に試合を行う。事前の確認の失敗は OllamaError として出す(試合は始めない)。

    読み込みの失敗はそのモデルの試合を飛ばし、load_failures に残して残りのモデルを続ける。
    """
    planned = plan_matches(cfg)
    started_at = _now_iso()
    start = clock()
    server_version = preflight(cfg, client)
    outcomes: list = []
    warmup: dict = {}
    load_failures: dict = {}
    status = "completed"
    current_model = None
    try:
        for pm in planned:
            if clock() - start > cfg.max_seconds:
                status = "truncated"
                break
            if pm.model != current_model:
                current_model = pm.model
                try:
                    warmup[pm.model] = warm_up(pm.model, cfg, client, pm.scenario)
                except OllamaError as e:
                    load_failures[pm.model] = str(e)
            if pm.model in load_failures:
                continue
            outcome = run_match(pm, cfg, client)
            outcomes.append(outcome)
            if on_progress is not None:
                on_progress(outcome, len(outcomes), len(planned))
    except KeyboardInterrupt:
        status = "interrupted"
    return BenchResult(cfg, server_version, len(planned), outcomes, status, started_at, _now_iso(), warmup,
                       load_failures)


__all__ = ["MatchOutcome", "BenchResult", "llm_result_of", "preflight", "warm_up",
           "run_match", "run_benchmark"]
