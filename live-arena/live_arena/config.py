"""試合設定の型(MatchConfig / SideConfig / AgentSpec / ApprovalPolicy)・速度表・JSON からの検証。

名前(ゲーム・シナリオ・方針)の検証は play-console のゲーム定義に委ね、その日本語のエラー
(選べる値の一覧つき)をそのまま使う。エンジン名(省略時はモック)は live_arena.games の登録表で確かめ、
シナリオ・方針はそのエンジンのゲーム定義で確かめる。外部エージェントの URL は HttpBot と同じ規則
(127.0.0.1 / localhost のみ)で確かめる。種類 ollama(ローカル LLM)はモデル名・接続先(同じ規則)・期限を確かめる。
"""
import dataclasses
from dataclasses import dataclass, field
from typing import Literal, Optional
from urllib.parse import urlparse

from play_console.games import GAMES, get_game

Operator = Literal["agent", "human", "agent_approval"]
DecisionMode = Literal["sync", "realtime"]

OPERATORS = ("agent", "human", "agent_approval")
MODES = ("sync", "realtime")
AGENT_KINDS = ("policy", "http", "ollama")
ON_TIMEOUT = ("execute", "wait")
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
OLLAMA_DEFAULT_TIMEOUT = 60.0      # 種類 ollama の応答の期限の既定(秒)
OLLAMA_MAX_TIMEOUT = 600.0         # LLM ボットの判断1回の期限の上限(秒)
MODEL_NAME_MAX = 200

# 1秒あたりの tick 数。None は待ち時間を入れない「最速」(2.2)
SPEEDS = {"0.5x": 2.5, "1x": 5.0, "2x": 10.0, "4x": 20.0, "max": None}
DEFAULT_SPEED = "1x"


class ConfigError(ValueError):
    """設定の誤り。日本語の理由(選べる値の一覧を含む)を持つ。"""


def _choices_error(kind, name, choices):
    return ConfigError(f"{kind}「{name}」はありません。選べる値: {', '.join(choices)}")


def tick_seconds(speed):
    """速さの名前から1tickあたりの秒数を返す。最速は None。"""
    if speed not in SPEEDS:
        raise _choices_error("速さ", speed, SPEEDS)
    tps = SPEEDS[speed]
    return None if tps is None else 1.0 / tps


@dataclass(frozen=True)
class AgentSpec:
    kind: Literal["policy", "http", "ollama"]
    name: Optional[str] = None       # kind=policy: play_console の方針名
    url: Optional[str] = None        # kind=http: loopback の /decide / kind=ollama: loopback の接続先(None は既定)
    timeout_s: float = 10.0
    model: Optional[str] = None      # kind=ollama: ローカル LLM のモデル名(他の種類では None)


@dataclass(frozen=True)
class ApprovalPolicy:
    pause_on_proposal: bool = True
    timeout_s: Optional[float] = None   # None=期限なし
    on_timeout: Literal["execute", "wait"] = "wait"


@dataclass(frozen=True)
class SideConfig:
    agent: AgentSpec
    operator: Operator = "agent"


@dataclass(frozen=True)
class MatchConfig:
    game: str
    scenario: str
    seed: Optional[int]
    max_ticks: Optional[int]
    sides: tuple
    mode: DecisionMode = "sync"
    speed: str = DEFAULT_SPEED
    approval: ApprovalPolicy = field(default_factory=ApprovalPolicy)
    engine: str = "mock"             # エンジン名(mock / real。既定はモック)

    def to_dict(self):
        """JSON にできる辞書(parse_match_config で同じ設定に戻る)。"""
        d = dataclasses.asdict(self)
        d["sides"] = list(d["sides"])
        return d


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _dict(v, what):
    if v is None:
        return {}
    if not isinstance(v, dict):
        raise ConfigError(f"{what}はオブジェクト(キーと値の組)で指定してください")
    return v


def _check_url(url, what="外部エージェントの URL", example="http://127.0.0.1:8765/decide"):
    if not isinstance(url, str) or not url:
        raise ConfigError(f"{what}を指定してください(例: {example})")
    try:
        parsed = urlparse(url)
        host = parsed.hostname
    except ValueError:
        raise ConfigError(f"{what}「{url}」を解釈できません") from None
    if parsed.scheme != "http":
        raise ConfigError(f"{what}「{url}」は http:// で始めてください")
    if host not in LOOPBACK_HOSTS:
        raise ConfigError(f"{what}「{url}」は使えません。"
                          "自分のPC(127.0.0.1 / localhost)を指す URL だけを指定できます")


def _parse_ollama(raw):
    model = raw.get("model")
    if not isinstance(model, str) or not (1 <= len(model.strip()) <= MODEL_NAME_MAX):
        raise ConfigError(f"ローカルLLMのモデル名を指定してください(例: qwen3.5:4b)。"
                          f"前後の空白を除いて1〜{MODEL_NAME_MAX}文字の文字列です")
    url = raw.get("url")
    if url is not None:
        _check_url(url, "ローカルLLMの接続先", "http://127.0.0.1:11434")
    timeout = raw.get("timeout_s", OLLAMA_DEFAULT_TIMEOUT)
    if not _is_num(timeout) or timeout <= 0 or timeout > OLLAMA_MAX_TIMEOUT:
        raise ConfigError(f"ローカルLLMの応答の期限「{timeout}」は 0 より大きく "
                          f"{OLLAMA_MAX_TIMEOUT:g} 以下の秒数で指定してください")
    return AgentSpec(kind="ollama", model=model.strip(), url=url, timeout_s=float(timeout))


def _parse_agent(spec, raw):
    raw = _dict(raw, "エージェント")
    kind = raw.get("kind", "policy")
    if kind not in AGENT_KINDS:
        raise _choices_error("エージェントの種類", kind, AGENT_KINDS)
    if kind == "ollama":
        return _parse_ollama(raw)
    timeout = raw.get("timeout_s", 10.0)
    if not _is_num(timeout) or timeout <= 0:
        raise ConfigError(f"エージェントの応答の期限「{timeout}」は正の秒数で指定してください")
    if kind == "policy":
        name = raw.get("name") or spec.default_opponent
        if name not in spec.policies:
            raise _choices_error("方針", name, spec.policies)
        return AgentSpec(kind="policy", name=name, timeout_s=float(timeout))
    url = raw.get("url")
    _check_url(url)
    return AgentSpec(kind="http", url=url, timeout_s=float(timeout))


def _parse_side(spec, raw):
    raw = _dict(raw, "陣営の設定")
    operator = raw.get("operator", "agent")
    if operator not in OPERATORS:
        raise _choices_error("操作者", operator, OPERATORS)
    return SideConfig(agent=_parse_agent(spec, raw.get("agent")), operator=operator)


def _parse_approval(raw):
    raw = _dict(raw, "承認の設定")
    pause = raw.get("pause_on_proposal", True)
    if not isinstance(pause, bool):
        raise ConfigError("提案が届いたときに一時停止するか(pause_on_proposal)は true / false で指定してください")
    timeout = raw.get("timeout_s")
    if timeout is not None and (not _is_num(timeout) or timeout <= 0):
        raise ConfigError(f"承認の期限「{timeout}」は正の秒数か、期限なし(null)で指定してください")
    on_timeout = raw.get("on_timeout", "wait")
    if on_timeout not in ON_TIMEOUT:
        raise _choices_error("期限切れのときの扱い", on_timeout, ON_TIMEOUT)
    return ApprovalPolicy(pause_on_proposal=pause, timeout_s=None if timeout is None else float(timeout),
                          on_timeout=on_timeout)


def parse_match_config(doc):
    """JSON の辞書から MatchConfig を作る。不正なら日本語の理由つきの ConfigError。"""
    if not isinstance(doc, dict):
        raise ConfigError("試合の設定はオブジェクト(キーと値の組)で指定してください")
    game = doc.get("game")
    if game is None:
        raise ConfigError(f"ゲームを指定してください。選べる値: {', '.join(GAMES)}")
    try:
        get_game(game)
    except ValueError as e:
        raise ConfigError(str(e)) from None
    engine = doc.get("engine")
    if engine is None:
        engine = "mock"
    from .games import get_live_game  # games が config の定数を使うため、ここで読み込む
    try:
        spec = get_live_game(game, engine if isinstance(engine, str) else str(engine)).spec
    except ValueError as e:
        raise ConfigError(str(e)) from None
    scenario = doc.get("scenario") or spec.default_scenario
    try:
        spec.make_scenario(scenario)
    except ValueError as e:
        raise ConfigError(str(e)) from None
    seed = doc.get("seed")
    if seed is not None and not _is_int(seed):
        raise ConfigError(f"乱数シード「{seed}」は整数で指定してください")
    max_ticks = doc.get("max_ticks")
    if max_ticks is not None and (not _is_int(max_ticks) or max_ticks < 1):
        raise ConfigError(f"最大tick「{max_ticks}」は1以上の整数で指定してください")
    raw_sides = doc.get("sides")
    if raw_sides is None:
        raw_sides = [{}, {}]
    if not isinstance(raw_sides, (list, tuple)) or len(raw_sides) != 2:
        raise ConfigError("陣営の設定は先手・後手の2つを並べて指定してください")
    sides = tuple(_parse_side(spec, s) for s in raw_sides)
    mode = doc.get("mode", "sync")
    if mode not in MODES:
        raise _choices_error("判断モード", mode, MODES)
    speed = doc.get("speed", DEFAULT_SPEED)
    if speed not in SPEEDS:
        raise _choices_error("速さ", speed, SPEEDS)
    return MatchConfig(game=spec.name, scenario=scenario, seed=seed, max_ticks=max_ticks, sides=sides,
                       mode=mode, speed=speed, approval=_parse_approval(doc.get("approval")), engine=engine)
