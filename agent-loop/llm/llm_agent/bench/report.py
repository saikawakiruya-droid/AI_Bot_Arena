"""ベンチマークのモデルごとの集計と、JSON・Markdown・判断ごとの記録(JSONL)の保存(要件 9.1–9.6)。

- 集計は結果から毎回計算する。エラーの試合は勝敗・勝率・所要時間から除き、errors に数える(判断の集計には含める)。
- 勝率・得点率(勝ち1・引き分け0.5)の95%信頼区間は runner の Wilson 区間(arena_runner.metrics.wilson)。
- ファイル名は実行日時を含み、同名があれば -2, -3 ... を付けて既存のファイルを上書きしない。
"""
import dataclasses
import json
import pathlib
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from arena_runner.metrics import wilson

from ..stats import DecisionStats, summarize_decisions

FORMAT = "llm-bench/1"
STATUS_JA = {"completed": "完了", "truncated": "打ち切り", "interrupted": "中断"}


@dataclass(frozen=True)
class ModelSummary:
    games: int                          # エラーを除いた試合数
    wins: int
    losses: int
    draws: int
    errors: int
    win_rate: float
    win_rate_ci: tuple
    score_rate: float
    score_rate_ci: tuple
    avg_match_s: Optional[float]
    decisions: DecisionStats

    def to_dict(self) -> dict:
        d = {f.name: getattr(self, f.name) for f in dataclasses.fields(self) if f.name != "decisions"}
        d["win_rate_ci"] = list(self.win_rate_ci)
        d["score_rate_ci"] = list(self.score_rate_ci)
        d["decisions"] = self.decisions.to_dict()
        return d


def _summarize(outcomes) -> ModelSummary:
    played = [o for o in outcomes if o.llm_result != "error"]
    wins = sum(1 for o in played if o.llm_result == "win")
    losses = sum(1 for o in played if o.llm_result == "loss")
    draws = sum(1 for o in played if o.llm_result == "draw")
    n = len(played)
    score = wins + 0.5 * draws
    return ModelSummary(
        games=n, wins=wins, losses=losses, draws=draws, errors=len(outcomes) - n,
        win_rate=wins / n if n else 0.0, win_rate_ci=wilson(wins, n),
        score_rate=score / n if n else 0.0, score_rate_ci=wilson(score, n),
        avg_match_s=sum(o.wall_s for o in played) / n if n else None,
        decisions=summarize_decisions(d for o in outcomes for d in o.decisions),
    )


def aggregate(result) -> dict:
    """model → {"all": {"all": ..}, "opponent": {名前: ..}, "seat": {"0": .., "1": ..}}(値は ModelSummary)。"""
    cfg = result.config
    out = {}
    for model in cfg.models:
        mine = [o for o in result.outcomes if o.planned.model == model]
        out[model] = {
            "all": {"all": _summarize(mine)},
            "opponent": {op: _summarize([o for o in mine if o.planned.opponent == op]) for op in cfg.opponents},
            "seat": {str(s): _summarize([o for o in mine if o.planned.llm_seat == s]) for s in (0, 1)},
        }
    return out


def _summary_dict(summary: dict) -> dict:
    return {m: {group: {k: s.to_dict() for k, s in parts.items()} for group, parts in groups.items()}
            for m, groups in summary.items()}


def output_paths(out_dir: pathlib.Path, now: datetime) -> tuple:
    """(JSON, Markdown, JSONL) のパス。どれか1つでも既にあれば -2, -3 ... を付けた名前にする。"""
    out_dir = pathlib.Path(out_dir)
    stem = f"bench_{now:%Y%m%d-%H%M%S}"
    n = 1
    while True:
        base = stem if n == 1 else f"{stem}-{n}"
        paths = (out_dir / f"{base}.json", out_dir / f"{base}.md", out_dir / f"{base}_decisions.jsonl")
        if not any(p.exists() for p in paths):
            return paths
        n += 1


def _config_dict(cfg) -> dict:
    settings = dataclasses.asdict(cfg.settings)
    settings.pop("model", None)            # モデルは models で示す(計画の各モデルで差し替える)
    return {"models": list(cfg.models), "game": cfg.game, "scenarios": list(cfg.scenarios),
            "seeds": list(cfg.seeds), "opponents": list(cfg.opponents), "max_ticks": cfg.max_ticks,
            "max_matches": cfg.max_matches, "max_seconds": cfg.max_seconds, "settings": settings}


def _match_dict(o) -> dict:
    pm = o.planned
    return {"index": pm.index, "model": pm.model, "scenario": pm.scenario, "seed": pm.seed,
            "opponent": pm.opponent, "llm_seat": pm.llm_seat, "winner": o.winner, "llm_result": o.llm_result,
            "ticks": o.ticks, "end_reason": o.end_reason, "wall_s": o.wall_s, "error": o.error,
            "decisions": len(o.decisions), "decision_stats": summarize_decisions(o.decisions).to_dict()}


def report_dict(result, summary: dict) -> dict:
    failures = dict(result.load_failures)
    return {"format": FORMAT, "status": result.status, "partial": bool(failures), "load_failures": failures,
            "started_at": result.started_at,
            "finished_at": result.finished_at, "server_version": result.server_version,
            "config": _config_dict(result.config), "planned": result.planned, "warmup": result.warmup,
            "matches": [_match_dict(o) for o in result.outcomes], "summary": _summary_dict(summary)}


# --- Markdown ---
def _pct(v) -> str:
    return "-" if v is None else f"{v:.1%}"


def _num(v, fmt="{:.0f}") -> str:
    return "-" if v is None else fmt.format(v)


_HEAD = ("| {key} | 試合 | 勝-負-分 | エラー | 勝率 [95%区間] | 得点率 [95%区間] | 応答時間 平均/中央/最大 ms "
         "| 不正な応答率 | 待機率 | 無効率 | tok/s | 1試合の平均秒 |")
_RULE = "|" + "---|" * 12


def _row(key: str, s: ModelSummary) -> str:
    d = s.decisions
    lat = f"{_num(d.latency_mean_ms)}/{_num(d.latency_median_ms)}/{_num(d.latency_max_ms)}"
    return (f"| {key} | {s.games} | {s.wins}-{s.losses}-{s.draws} | {s.errors} "
            f"| {_pct(s.win_rate)} [{_pct(s.win_rate_ci[0])}, {_pct(s.win_rate_ci[1])}] "
            f"| {_pct(s.score_rate)} [{_pct(s.score_rate_ci[0])}, {_pct(s.score_rate_ci[1])}] "
            f"| {lat} | {_pct(d.malformed_rate)} | {_pct(d.wait_rate)} | {_pct(d.engine_invalid_rate)} "
            f"| {_num(d.tokens_per_s, '{:.1f}')} | {_num(s.avg_match_s, '{:.1f}')} |")


def render_markdown(result, summary: dict) -> str:
    cfg = result.config
    s = cfg.settings
    think = {True: "on", False: "off", None: "default"}[s.think]
    lines = [
        "# ローカル LLM ベンチマーク",
        "",
        f"- 状態: {STATUS_JA.get(result.status, result.status)}(計画 {result.planned} 試合のうち "
        f"{len(result.outcomes)} 試合を実行)",
        f"- 日時: {result.started_at} 〜 {result.finished_at}",
        f"- ゲーム: {cfg.game} / シナリオ: {', '.join(cfg.scenarios)} / シード: {', '.join(map(str, cfg.seeds))}"
        f" / 最大tick: {cfg.max_ticks if cfg.max_ticks is not None else '(シナリオのまま)'}",
        f"- 相手: {', '.join(cfg.opponents)}",
        f"- 判断の設定: 思考 {think} / 温度 {s.temperature:g} / 最大トークン {s.resolved_max_tokens()} / "
        f"期限 {s.timeout_s:g} 秒 / 直近の出来事 {s.recent_events} 件 / num_ctx {s.num_ctx}",
        f"- 上限: {cfg.max_matches} 試合・{cfg.max_seconds / 60:g} 分 / LLM サーバーの版: {result.server_version}",
        "",
        "## モデルごと",
        "",
        _HEAD.format(key="モデル"),
        _RULE,
    ]
    lines += [_row(m, groups["all"]["all"]) for m, groups in summary.items()]
    lines += ["", "## 相手ごと", "", _HEAD.format(key="モデル / 相手"), _RULE]
    lines += [_row(f"{m} / {op}", ms) for m, groups in summary.items() for op, ms in groups["opponent"].items()]
    lines += ["", "## 陣営ごと(LLM の席。0 が先手)", "", _HEAD.format(key="モデル / 席"), _RULE]
    lines += [_row(f"{m} / {seat}", ms) for m, groups in summary.items() for seat, ms in groups["seat"].items()]
    notes = []
    if result.status == "truncated":
        notes.append(f"- 打ち切り: 時間の上限({cfg.max_seconds / 60:g} 分)を超えたため、計画 {result.planned} 試合のうち "
                     f"{len(result.outcomes)} 試合で止めました")
    elif result.status == "interrupted":
        notes.append(f"- 中断: 利用者の中断により、計画 {result.planned} 試合のうち {len(result.outcomes)} 試合で止めました")
    for model, why in result.load_failures.items():
        notes.append(f"- 一部のみ: モデル {model} の読み込みに失敗したため、その試合を行いませんでした(理由: {why})")
    for o in result.outcomes:
        if o.llm_result == "error":
            pm = o.planned
            notes.append(f"- エラー: 試合 {pm.index}({pm.model} / {pm.scenario} / シード {pm.seed} / {pm.opponent} / "
                         f"席 {pm.llm_seat}): {o.error}(勝敗と所要時間から除外)")
    if notes:
        lines += ["", "## 注記", ""] + notes
    return "\n".join(lines) + "\n"


# --- 保存 ---
def _jsonl_lines(result):
    for o in result.outcomes:
        pm = o.planned
        head = {"match": pm.index, "model": pm.model, "scenario": pm.scenario, "seed": pm.seed,
                "opponent": pm.opponent, "llm_seat": pm.llm_seat}
        for d in o.decisions:
            yield json.dumps({**head, **d.to_dict()}, ensure_ascii=False)


def write_report(result, out_dir: pathlib.Path, now: datetime) -> tuple:
    """3つのファイル(JSON・Markdown・JSONL)を保存してパスを返す。保存先のフォルダが無ければ作る。"""
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = aggregate(result)
    json_path, md_path, jsonl_path = output_paths(out_dir, now)
    texts = (json.dumps(report_dict(result, summary), ensure_ascii=False, indent=2) + "\n",
             render_markdown(result, summary),
             "".join(line + "\n" for line in _jsonl_lines(result)))
    for path, text in zip((json_path, md_path, jsonl_path), texts):
        with open(path, "x", encoding="utf-8", newline="\n") as f:   # 既存のファイルは上書きしない
            f.write(text)
    return json_path, md_path, jsonl_path
