"""判断の設定(LlmSettings)と既定値・検証。

作った時点で値を確かめ、不正な値は項目名と許される範囲を含む日本語の LlmConfigError で拒む。
bool は数値として受け取らない。接続先はこのPC(127.0.0.1 または localhost)の http だけ。
"""
import dataclasses
import math
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
LOCAL_HOSTS = ("127.0.0.1", "localhost")
MODEL_NAME_MAX = 200
MAX_TOKENS_THINK = 2048
MAX_TOKENS_NO_THINK = 256


class LlmConfigError(ValueError):
    """判断の設定の誤り。日本語で、項目名と許される範囲を含む。"""


def local_url_problem(url) -> Optional[str]:
    """url がこのPCの http の接続先でなければ、その理由(日本語)を返す。問題が無ければ None。"""
    allowed = "http://127.0.0.1 または http://localhost で始まる接続先だけ使えます"
    if not isinstance(url, str) or not url:
        return f"接続先が指定されていません({allowed})"
    try:
        parsed = urlparse(url)
        host = parsed.hostname
    except ValueError:
        return f"接続先 {url!r} を解釈できません({allowed})"
    if parsed.scheme != "http" or host not in LOCAL_HOSTS:
        return f"接続先 {url!r} はこのPCの http ではありません({allowed})"
    return None


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _error(field, value, rule):
    return LlmConfigError(f"設定 {field} の値 {value!r} は使えません。{rule}")


@dataclass(frozen=True)
class LlmSettings:
    model: str                              # 1〜200文字、空白だけは不可
    think: Optional[bool] = False           # False: think=false を送る / True: think=true / None: 送らない
    temperature: float = 0.2                # 0.0〜2.0
    max_tokens: Optional[int] = None        # 1〜8192。None は think=True なら 2048、それ以外は 256
    timeout_s: float = 60.0                 # 0 より大きく 600 以下(判断1回の期限)
    load_timeout_s: float = 300.0           # 0 より大きく 1800 以下(読み込みの問い合わせの期限)
    recent_events: int = 8                  # 0〜50(ユーザー文に入れる直近の出来事の上限)
    num_ctx: int = 8192                     # 512〜131072
    keep_alive: str = "10m"
    with_reason: bool = False               # True なら応答の先頭に短い理由の欄を加える
    base_url: str = DEFAULT_BASE_URL        # http://127.0.0.1 または http://localhost のみ

    def __post_init__(self):
        if not isinstance(self.model, str) or not self.model.strip() or len(self.model) > MODEL_NAME_MAX:
            raise _error("model", self.model, f"空白だけでない1〜{MODEL_NAME_MAX}文字の文字列にしてください")
        if self.think is not None and not isinstance(self.think, bool):
            raise _error("think", self.think, "true・false・null(指定を送らない)のいずれかにしてください")
        self._float("temperature", 0.0, 2.0, "0.0 以上 2.0 以下の数")
        if self.max_tokens is not None:
            self._int("max_tokens", 1, 8192, "1 以上 8192 以下の整数、または null(自動)")
        self._float("timeout_s", 0.0, 600.0, "0 より大きく 600 以下の秒数", open_low=True)
        self._float("load_timeout_s", 0.0, 1800.0, "0 より大きく 1800 以下の秒数", open_low=True)
        self._int("recent_events", 0, 50, "0 以上 50 以下の整数")
        self._int("num_ctx", 512, 131072, "512 以上 131072 以下の整数")
        if not isinstance(self.keep_alive, str) or not self.keep_alive.strip():
            raise _error("keep_alive", self.keep_alive, "\"10m\" のような空でない文字列にしてください")
        if not isinstance(self.with_reason, bool):
            raise _error("with_reason", self.with_reason, "true または false にしてください")
        problem = local_url_problem(self.base_url)
        if problem:
            raise LlmConfigError(f"設定 base_url の値は使えません。{problem}")

    def _float(self, field, low, high, rule, *, open_low=False):
        v = getattr(self, field)
        ok = _is_number(v) and math.isfinite(v) and (v > low if open_low else v >= low) and v <= high
        if not ok:
            raise _error(field, v, rule + "にしてください")
        object.__setattr__(self, field, float(v))

    def _int(self, field, low, high, rule):
        v = getattr(self, field)
        if not (isinstance(v, int) and not isinstance(v, bool) and low <= v <= high):
            raise _error(field, v, rule + "にしてください")

    def resolved_max_tokens(self) -> int:
        """最大の生成トークン数。未指定なら思考ありで 2048、それ以外で 256。"""
        if self.max_tokens is not None:
            return self.max_tokens
        return MAX_TOKENS_THINK if self.think is True else MAX_TOKENS_NO_THINK

    @classmethod
    def from_dict(cls, d) -> "LlmSettings":
        """辞書から作る。未知のキー・model の欠け・型違い・範囲外は LlmConfigError。"""
        names = [f.name for f in dataclasses.fields(cls)]
        if not isinstance(d, dict):
            raise LlmConfigError(f"判断の設定は項目名と値の組(辞書)で指定してください。使える項目: {', '.join(names)}")
        unknown = sorted(str(k) for k in d if k not in names)
        if unknown:
            raise LlmConfigError(f"判断の設定に未知の項目があります: {', '.join(unknown)}。使える項目: {', '.join(names)}")
        if "model" not in d:
            raise LlmConfigError("判断の設定に model(モデル名、1〜200文字)がありません")
        return cls(**d)
