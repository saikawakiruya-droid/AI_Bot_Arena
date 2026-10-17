"""ベンチマークのコマンド: 引数の解釈 → 計画の表示 → 事前の確認 → 実行(各試合の後に進み具合を1行)→ 保存。

終了コード: 0 完了・打ち切り(保存済み)/ 2 指定の誤り / 3 サーバー・モデルが使えない(事前の確認の失敗は保存なし。
途中のモデルの読み込みの失敗は、そのモデルを飛ばして残りを続け、「一部のみ」として保存してから 3)/
4 保存の失敗(保存先に書けない。状態の表示はしてから)/ 130 中断(保存してから)。エラーは日本語で出し、トレースバックを出さない。

使い方: python agent-loop/llm/benchmark.py --models qwen3:4b[,別のモデル] [options]
"""
import argparse
import pathlib
import sys
from datetime import datetime
from typing import Callable, Optional

from .bench.plan import (DEFAULT_MAX_MATCHES, DEFAULT_OPPONENTS, BenchConfig, BenchConfigError, check_limits,
                         plan_matches, validate_config)
from .bench.report import STATUS_JA, write_report
from .bench.run import run_benchmark
from .ollama_client import OllamaClient, OllamaError
from .settings import DEFAULT_BASE_URL, LlmConfigError, LlmSettings

EXIT_OK, EXIT_USAGE, EXIT_UNAVAILABLE, EXIT_SAVE_FAILED, EXIT_INTERRUPTED = 0, 2, 3, 4, 130
DEFAULT_OUT = pathlib.Path(__file__).resolve().parents[1] / "results"
DEFAULT_MAX_MINUTES = 120.0
_THINK = {"on": True, "off": False, "default": None}
_RESULT_JA = {"win": "勝ち", "loss": "負け", "draw": "引き分け", "error": "エラー"}


class _Parser(argparse.ArgumentParser):
    """誤りを終了ではなく日本語の BenchConfigError にする。"""

    def error(self, message):
        if "--models" in message and "required" in message:
            raise BenchConfigError("--models(カンマ区切りのモデル名、例: qwen3:4b)を指定してください")
        raise BenchConfigError(f"引数の指定が正しくありません({message})。--help で使い方を確認してください")


def _number(kind, label):
    def conv(text):
        try:
            return kind(text)
        except ValueError:
            word = "整数" if kind is int else "数"
            raise argparse.ArgumentTypeError(f"{label}の値 {text!r} は{word}ではありません") from None
    conv.__name__ = label
    return conv


def _split(text: str) -> tuple:
    return tuple(p.strip() for p in text.split(",") if p.strip())


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="benchmark.py", description="ローカル LLM(Ollama)のモデルを、本物のエンジンの試合で比べるベンチマーク。")
    p.add_argument("--models", required=True, help="比べるモデル名(カンマ区切り、必須)。例: qwen3:4b,gemma3:4b")
    p.add_argument("--game", default="battlecats", help="ゲーム: battlecats | clash(既定 battlecats)")
    p.add_argument("--scenarios", default="basic", help="シナリオ(カンマ区切り、既定 basic)")
    p.add_argument("--seeds", default="1,2", help="シード(カンマ区切りの整数、既定 1,2)")
    p.add_argument("--opponents", default=None,
                   help="相手(カンマ区切り。builtin:<名前> | preset:<名前>。既定はゲームごとに "
                        + " / ".join(f"{g}: {','.join(v)}" for g, v in DEFAULT_OPPONENTS.items()) + ")")
    p.add_argument("--max-ticks", type=_number(int, "最大tick"), default=None, help="最大tick の差し替え(既定はシナリオのまま)")
    p.add_argument("--max-matches", type=_number(int, "試合数の上限"), default=DEFAULT_MAX_MATCHES,
                   help=f"試合数の上限(既定 {DEFAULT_MAX_MATCHES})")
    p.add_argument("--max-minutes", type=_number(float, "時間の上限"), default=DEFAULT_MAX_MINUTES,
                   help=f"時間の上限(分、既定 {DEFAULT_MAX_MINUTES:g})。超えたら残りを始めず打ち切り")
    p.add_argument("--think", choices=tuple(_THINK), default="off",
                   help="思考モード: on | off | default(指定を送らない)。既定 off")
    p.add_argument("--temperature", type=_number(float, "温度"), help="温度(0.0〜2.0、既定 0.2)")
    p.add_argument("--max-tokens", type=_number(int, "最大トークン数"), help="最大の生成トークン数(既定 思考なし 256 / あり 2048)")
    p.add_argument("--timeout", type=_number(float, "期限"), help="判断1回の期限(秒、既定 60)")
    p.add_argument("--recent-events", type=_number(int, "直近の出来事の件数"), help="直近の出来事の件数(既定 8)")
    p.add_argument("--num-ctx", type=_number(int, "num_ctx"), help="文脈の長さ(既定 8192)")
    p.add_argument("--with-reason", action="store_true", help="応答に短い理由の欄を加える")
    p.add_argument("--out", default=None, help="保存先のフォルダ(既定 agent-loop/llm/results)")
    p.add_argument("--ollama-url", default=DEFAULT_BASE_URL, help=f"Ollama の接続先(このPCのみ、既定 {DEFAULT_BASE_URL})")
    return p


def _seed(text: str):
    try:
        return int(text)
    except ValueError:
        return text            # validate_config が「整数ではありません」と知らせる


def parse_config(argv: list) -> tuple:
    """(設定, 保存先, Ollama の URL)。誤りは BenchConfigError / LlmConfigError。"""
    a = build_parser().parse_args(argv)
    models = _split(a.models)
    settings_kw = {"think": _THINK[a.think], "with_reason": a.with_reason, "base_url": a.ollama_url}
    for key, value in (("temperature", a.temperature), ("max_tokens", a.max_tokens), ("timeout_s", a.timeout),
                       ("recent_events", a.recent_events), ("num_ctx", a.num_ctx)):
        if value is not None:
            settings_kw[key] = value
    settings = LlmSettings(model=models[0] if models else "-", **settings_kw)
    opponents = _split(a.opponents) if a.opponents is not None else DEFAULT_OPPONENTS.get(a.game, ())
    cfg = BenchConfig(models=models, game=a.game, scenarios=_split(a.scenarios),
                      seeds=tuple(_seed(s) for s in _split(a.seeds)), opponents=tuple(opponents),
                      settings=settings, max_ticks=a.max_ticks, max_matches=a.max_matches,
                      max_seconds=a.max_minutes * 60.0)
    validate_config(cfg)
    out = pathlib.Path(a.out) if a.out is not None else DEFAULT_OUT
    return cfg, out, a.ollama_url


def _shown(path: pathlib.Path) -> str:
    """表示用のパス(作業フォルダの下なら相対パス。それ以外は指定されたとおり)。"""
    try:
        return str(pathlib.Path(path).resolve().relative_to(pathlib.Path.cwd().resolve()))
    except (ValueError, OSError):
        return str(path)


def main(argv: Optional[list] = None, *, stdout=None, stderr=None,
         client_factory: Callable[[str], OllamaClient] = OllamaClient,
         now: Callable[[], datetime] = datetime.now) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    argv = sys.argv[1:] if argv is None else list(argv)

    def say(text):
        print(text, file=stdout, flush=True)

    try:
        cfg, out_dir, url = parse_config(argv)
        planned = plan_matches(cfg)
        check_limits(cfg, planned)
    except SystemExit as e:            # --help
        return e.code if isinstance(e.code, int) else EXIT_OK
    except (BenchConfigError, LlmConfigError) as e:
        print(f"エラー: {e}", file=stderr)
        return EXIT_USAGE

    say(f"計画: {len(planned)} 試合(モデル {len(cfg.models)} × シナリオ {len(cfg.scenarios)} × シード "
        f"{len(cfg.seeds)} × 相手 {len(cfg.opponents)} × 席 2)。ゲーム {cfg.game}、上限 {cfg.max_matches} 試合・"
        f"{cfg.max_seconds / 60:g} 分")

    def progress(outcome, i, n):
        pm = outcome.planned
        lat = [d.latency_ms for d in outcome.decisions]
        mean = f"{sum(lat) / len(lat):.0f} ms" if lat else "- ms"
        extra = f" ({outcome.error})" if outcome.error else f" tick {outcome.ticks}"
        say(f"[{i}/{n}] {pm.model} {pm.scenario} シード{pm.seed} 相手 {pm.opponent} 席{pm.llm_seat}: "
            f"{_RESULT_JA[outcome.llm_result]}{extra} 判断 {len(lat)} 回 平均応答 {mean}")

    try:
        client = client_factory(url)
        say("事前の確認: LLM サーバーとモデルを確かめています ...")
        result = run_benchmark(cfg, client, on_progress=progress)
    except OllamaError as e:
        print(f"エラー: {e}", file=stderr)
        return EXIT_UNAVAILABLE
    except KeyboardInterrupt:
        print("中断しました(試合は始まっていません)", file=stderr)
        return EXIT_INTERRUPTED

    say(f"状態: {STATUS_JA.get(result.status, result.status)}({len(result.outcomes)}/{result.planned} 試合)")
    try:
        paths = write_report(result, out_dir, now())
    except OSError as e:
        print(f"エラー: 結果を保存できません(保存先 {_shown(out_dir)}: {e.strerror or e})。"
              "--out で書き込めるフォルダを指定してください", file=stderr)
        return EXIT_SAVE_FAILED
    for p in paths:
        say(f"保存: {_shown(p)}")
    for model, why in result.load_failures.items():
        print(f"エラー: モデル {model} の読み込みに失敗したため、その試合を飛ばしました(結果は一部のみ): {why}",
              file=stderr)
    if result.status == "interrupted":
        return EXIT_INTERRUPTED
    return EXIT_UNAVAILABLE if result.load_failures else EXIT_OK
