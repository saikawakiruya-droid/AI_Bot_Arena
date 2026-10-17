"""LLM ボット: 観測から日本語の問い合わせを作ってローカル LLM に送り、応答を契約の行動にして返す。

失敗(時間切れ・通信不能・サーバーのエラー・不正な応答)は判断の記録に残し、既定では待機を返す
(on_failure="raise" なら記録してから LlmDecisionError を出す)。行動の有効・無効は判定しない(要件 2.7)。
1回の判断ごとに独立した問い合わせを送り、以前の応答文は次の問い合わせに含めない(要件 1.7)。
エンジンのフック(on_events・on_action_result)があれば直近の出来事と前回の行動の結果に使い、
無くても判断を続ける(要件 6.2)。状態はボット1体の中だけ(試合ごとに新しいボットを作る)。
runner とエンジンは読み込まない。
"""
import collections
import dataclasses
import time
from dataclasses import dataclass
from typing import Callable, Optional

from .digest import digest_event
from .ollama_client import OllamaClient, OllamaError
from .prompts import PromptContext, build_messages, build_system, build_user
from .schemas import ACTION_FIELDS, action_schema, extract_reason, parse_action
from .settings import LlmSettings

DETAIL_MAX = 200
OUTCOMES = ("ok", "malformed", "timeout", "unavailable", "server_error")
ON_FAILURE = ("wait", "raise")
WAIT = {"action": "wait"}

# OllamaError.kind → 判断の記録の結果の種類
_KIND_TO_OUTCOME = {"unavailable": "unavailable", "timeout": "timeout", "server_error": "server_error",
                    "model_not_found": "server_error", "bad_response": "malformed"}


@dataclass
class DecisionRecord:
    """1回の decide に1件。エンジンでの結果(engine_valid・engine_reason)は後から書き足す。"""
    tick: int
    outcome: str                           # OUTCOMES のいずれか
    action: dict                           # 返した行動(失敗なら待機)
    waited: bool                           # 返した行動が待機か(選んだ待機と失敗の待機の両方)
    latency_ms: int                        # decide の開始から終了まで
    detail: Optional[str] = None           # 失敗の詳細(日本語、200文字まで)
    reason_text: Optional[str] = None      # with_reason のときの LLM の理由(80文字まで)
    prompt_chars: int = 0
    prompt_tokens: Optional[int] = None
    eval_tokens: Optional[int] = None
    prompt_eval_ms: Optional[float] = None
    eval_ms: Optional[float] = None
    load_ms: Optional[float] = None
    thinking_chars: int = 0
    engine_valid: Optional[bool] = None
    engine_reason: Optional[str] = None

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["action"] = dict(self.action)
        return d


class LlmDecisionError(RuntimeError):
    """判断の失敗(on_failure="raise" のとき)。str(e) は日本語の理由、record はその判断の記録。"""

    def __init__(self, message: str, record: DecisionRecord):
        super().__init__(message)
        self.record = record


def _failure_detail(error: OllamaError, settings: LlmSettings) -> str:
    if error.kind == "timeout":
        return f"ローカルLLMの応答が{settings.timeout_s:g}秒以内に届きませんでした"
    if error.kind == "bad_response":
        return f"ローカルLLMの応答が行動の形ではありません: {error}"
    return str(error)


class LlmBot:
    """観測を受けて行動を返すボット(decide)。任意のフック on_events・on_action_result に対応する。"""

    def __init__(self, game: str, catalog: dict, settings: LlmSettings, *, player: Optional[int] = None,
                 client: Optional[OllamaClient] = None, on_failure: str = "wait",
                 name: Optional[str] = None) -> None:
        if game not in ACTION_FIELDS:
            raise ValueError(f"ゲーム {game!r} には対応していません(選べる値: {', '.join(ACTION_FIELDS)})")
        if on_failure not in ON_FAILURE:
            raise ValueError(f"on_failure の値 {on_failure!r} は使えません(選べる値: {', '.join(ON_FAILURE)})")
        if not isinstance(settings, LlmSettings):
            raise ValueError("settings には LlmSettings を渡してください")
        self.game = game
        self.catalog = catalog
        self.settings = settings
        self.player = player
        self.on_failure = on_failure
        self.client = client if client is not None else OllamaClient(settings.base_url)
        self.name = name or f"llm:{settings.model}"
        self.decisions: list = []
        self._schema = action_schema(game, settings.with_reason)
        self._system: Optional[str] = None
        self._system_player: Optional[int] = None
        # 直近の出来事: 新しいものから recent_events 件までの生のイベント(要約は判断時に自陣から見て作る)
        self._events = collections.deque(maxlen=settings.recent_events)
        self._unseen = 0           # _events の末尾のうち、まだ問い合わせに出していない件数
        self._omitted = 0          # 問い合わせに出す前にあふれた件数(次の問い合わせで示して 0 に戻す)
        self._last_action: Optional[dict] = None
        self._last_valid: Optional[bool] = None
        self._last_reason: Optional[str] = None

    @staticmethod
    def factory(game: str, catalog: dict, settings: LlmSettings,
                client: Optional[OllamaClient] = None) -> Callable[[int, int], "LlmBot"]:
        """runner の実行時登録用: (シード, 陣営) から試合ごとに新しいボットを作る関数を返す。"""
        def make(seed: int, seat: int) -> "LlmBot":
            return LlmBot(game, catalog, settings, player=seat, client=client)
        return make

    def stats(self):
        """これまでの判断の記録の集計(DecisionStats)。"""
        from .stats import summarize_decisions   # 層の向き(bot → stats)を保つため、ここで読み込む
        return summarize_decisions(self.decisions)

    # --- エンジンのフック ---
    def _push_events(self, events) -> None:
        limit = self.settings.recent_events
        if limit == 0 or not events:
            return
        for ev in events:
            if not isinstance(ev, dict) or digest_event(ev, self.game, 0) is None:   # match_end などは要約しない
                continue
            if len(self._events) == limit and self._unseen == limit:
                self._omitted += 1        # 一度も見せずに押し出される
            self._events.append(ev)
            self._unseen = min(self._unseen + 1, limit)

    def on_events(self, events: list) -> None:
        """前回の通知以降のイベント。直近の出来事として新しいものから設定の件数まで溜める(要件 1.6)。"""
        self._push_events(events)

    def on_action_result(self, result: dict) -> None:
        """自陣の行動結果だけを、直前の判断の記録と次の問い合わせの「前回の結果」に書き足す(要件 1.5, 5.3)。"""
        if not isinstance(result, dict) or self.player is None or result.get("player") != self.player:
            return
        if not self.decisions:
            return
        valid = result.get("valid")
        reason = result.get("reason")
        rec = self.decisions[-1]
        rec.engine_valid = valid if isinstance(valid, bool) else None
        rec.engine_reason = reason if rec.engine_valid is False and isinstance(reason, str) else None
        self._last_valid = rec.engine_valid
        self._last_reason = rec.engine_reason
        self._push_events(result.get("events"))

    # --- 判断 ---
    def _system_for(self, player: int) -> str:
        if self._system is None or self._system_player != player:   # 試合中は固定(初回だけ作る)
            self._system = build_system(self.game, self.catalog, player, self.settings.with_reason)
            self._system_player = player
        return self._system

    def _context(self, player: int) -> PromptContext:
        recent = tuple(digest_event(ev, self.game, player) for ev in self._events)
        ctx = PromptContext(recent=recent, omitted=self._omitted, last_action=self._last_action,
                            last_valid=self._last_valid, last_reason=self._last_reason,
                            max_ticks=self.catalog.get("max_ticks") if isinstance(self.catalog, dict) else None)
        self._unseen = 0
        self._omitted = 0
        return ctx

    def decide(self, observation: dict) -> dict:
        start = time.monotonic()
        player = observation.get("player", self.player if self.player is not None else 0)
        if self.player is None:
            self.player = player
        messages = build_messages(self._system_for(player), build_user(self.game, observation, self._context(player)))
        rec = DecisionRecord(tick=observation.get("tick", 0), outcome="ok", action=dict(WAIT), waited=True,
                             latency_ms=0, prompt_chars=sum(len(m["content"]) for m in messages))
        s = self.settings
        options = {"temperature": s.temperature, "num_predict": s.resolved_max_tokens(), "num_ctx": s.num_ctx}
        try:
            result = self.client.chat(s.model, messages, self._schema, think=s.think, options=options,
                                      keep_alive=s.keep_alive, timeout_s=s.timeout_s)
        except OllamaError as e:
            return self._fail(rec, start, _KIND_TO_OUTCOME.get(e.kind, "server_error"), _failure_detail(e, s))
        rec.prompt_tokens = result.prompt_tokens
        rec.eval_tokens = result.eval_tokens
        rec.prompt_eval_ms = result.prompt_eval_ms
        rec.eval_ms = result.eval_ms
        rec.load_ms = result.load_ms
        rec.thinking_chars = result.thinking_chars
        if s.with_reason:
            rec.reason_text = extract_reason(result.content)
        action, problem = parse_action(result.content, self.game)
        if action is None:
            return self._fail(rec, start, "malformed", f"ローカルLLMの応答が行動の形ではありません: {problem}")
        rec.action = action
        rec.waited = action["action"] == "wait"
        return self._finish(rec, start)

    def _finish(self, rec: DecisionRecord, start: float) -> dict:
        rec.latency_ms = int((time.monotonic() - start) * 1000)
        self.decisions.append(rec)
        self._last_action = dict(rec.action)
        self._last_valid = None
        self._last_reason = None
        return dict(rec.action)

    def _fail(self, rec: DecisionRecord, start: float, outcome: str, detail: str) -> dict:
        rec.outcome = outcome
        rec.detail = detail[:DETAIL_MAX]
        rec.action = dict(WAIT)
        rec.waited = True
        action = self._finish(rec, start)
        if self.on_failure == "raise":
            raise LlmDecisionError(rec.detail, rec)
        return action
