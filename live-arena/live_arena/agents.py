"""エージェントの非同期呼び出し(AgentWorker)と、設定からのエージェントの組み立て(make_agent)。

AgentWorker は陣営ごとに1本の別スレッドを持ち、依頼(観測)を先着順に1件ずつ decide に渡す。
呼び出し側(試合スレッド)は submit で依頼を積むだけで待たない。応答・例外・所要時間(Clock で測る)は
AgentReply として on_reply に渡す(本番では試合スレッドの受信箱への投函)。
decide の例外はすべて捕まえて error に入れる。形式の壊れた行動もそのまま渡す(判定はエンジン)。
"""
import queue
import threading
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

from agent_mock import AgentMock
from arena_interface.http_client import HttpBot


class SupportsDecide(Protocol):
    def decide(self, observation: dict) -> object: ...


@dataclass(frozen=True)
class AgentReply:
    player: int
    request_id: str                  # 観測を作った判断点の decision_id
    action: object                   # decide の戻り値(形式不正もそのまま)。例外なら None
    error: Optional[BaseException]
    latency_ms: int                  # Clock で測った所要時間


_STOP = object()


class AgentWorker:
    def __init__(self, player, agent, clock, on_reply: Callable[[AgentReply], None]):
        self.player, self.agent, self.clock, self.on_reply = player, agent, clock, on_reply
        self.callback_errors = []        # on_reply が投げた例外(スレッドは止めない)
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        self._pending = 0
        self._closed = False
        self._thread = threading.Thread(target=self._run, name=f"agent-worker-{player}", daemon=True)
        self._thread.start()

    def submit(self, request_id, observation):
        """依頼を積んですぐ戻る。先着順に別スレッドで decide する。"""
        with self._lock:
            if self._closed:
                raise RuntimeError("エージェントの呼び出しは終了しています")
            self._pending += 1
        self._queue.put((request_id, observation))

    def busy(self):
        """応答を返していない依頼があれば True。"""
        with self._lock:
            return self._pending > 0

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._queue.put(_STOP)

    def _run(self):
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            request_id, observation = item
            start = self.clock.now()
            action, error = None, None
            try:
                action = self.agent.decide(observation)
            except Exception as e:  # 通信エラー・タイムアウト・壊れた応答を含むすべて(3.9)
                error = e
            latency_ms = int(round(max(0.0, self.clock.now() - start) * 1000))
            reply = AgentReply(player=self.player, request_id=request_id, action=action,
                               error=error, latency_ms=latency_ms)
            try:
                self.on_reply(reply)
            except Exception as e:
                self.callback_errors.append(f"{type(e).__name__}: {e}")
            finally:
                with self._lock:
                    self._pending -= 1


def make_agent(spec, game, scenario, player):
    """設定のエージェントを作る。policy → AgentMock(方針)、http → HttpBot(url, timeout=timeout_s)、
    ollama → 試合のゲームとシナリオのカタログを使う LlmBot(失敗を LlmDecisionError で知らせる)。

    game は LiveGame(spec 属性に play_console の GameSpec を持つ)か GameSpec そのもの。
    方針名が無ければ play_console と同じ日本語の ValueError。
    """
    if spec.kind == "http":
        return HttpBot(spec.url, timeout=spec.timeout_s)
    if spec.kind == "policy":
        game_spec = getattr(game, "spec", game)
        return AgentMock(game_spec.make_policy(spec.name, scenario, player))
    if spec.kind == "ollama":
        from llm_agent import LlmBot, LlmSettings   # 種類 ollama のときだけ読み込む
        from llm_agent.settings import DEFAULT_BASE_URL
        game_spec = getattr(game, "spec", game)
        settings = LlmSettings(model=spec.model, timeout_s=spec.timeout_s, base_url=spec.url or DEFAULT_BASE_URL)
        return LlmBot(game_spec.name, game_spec.catalog(scenario), settings, player=player, on_failure="raise")
    raise ValueError(f"エージェントの種類「{spec.kind}」はありません。選べる値: policy, http, ollama")
