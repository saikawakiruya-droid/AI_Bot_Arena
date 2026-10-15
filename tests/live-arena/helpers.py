"""live-arena のテスト共通部品。

- 読み込みパスの設定: live-arena・play-console・各ノードのフォルダを sys.path に足す。
- GatedAgent: テストが応答のタイミングを決められるテスト用エージェント。
"""
import pathlib
import queue
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIVE_DIR = ROOT / "live-arena"
NODE_DIRS = ("arena-interface", "game-battlecats/mock", "game-clash/mock", "agent-loop/mock", "play-console")

for _p in (LIVE_DIR, *(ROOT / d for d in NODE_DIRS)):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

WAIT = {"action": "wait"}


class GatedAgent:
    """decide(obs) が、テストが release() するまで戻らないエージェント。

    - 呼ばれた観測は calls に順に記録し、wait_called(n) で n 回目の呼び出しを待てる。
    - release(action) で1回分の応答を解放する。error を渡すとその例外を投げる。
    - 解放が gate_timeout 秒来なければ TimeoutError(テストが固まらないようにするため)。
    """

    def __init__(self, gate_timeout=5.0):
        self.calls = []
        self.gate_timeout = gate_timeout
        self._replies = queue.Queue()
        self._cond = threading.Condition()

    def decide(self, obs):
        with self._cond:
            self.calls.append(obs)
            self._cond.notify_all()
        try:
            action, error = self._replies.get(timeout=self.gate_timeout)
        except queue.Empty:
            raise TimeoutError("GatedAgent: 応答が解放されませんでした") from None
        if error is not None:
            raise error
        return action

    def release(self, action=WAIT, error=None):
        """次の(または待っている)decide の応答を1回分解放する。"""
        self._replies.put((action, error))

    def wait_called(self, n=1, timeout=5.0):
        """decide が通算 n 回呼ばれるまで待つ。間に合えば True。"""
        with self._cond:
            return self._cond.wait_for(lambda: len(self.calls) >= n, timeout)


def drive_session(session, inbox, now=0.0, timeout=5.0):
    """試合スレッドの代わりに ArenaSession を最後まで同期的に回し、MatchResult を返す。

    判断点を開く前に受信箱に届いている応答をすべて渡し(リアルタイムの応答)、同期の判断は
    応答が届くまで受信箱を待つ。承認・人間の入力は扱わない(エージェントの操作者向け)。
    """
    while not session.finished():
        if session.at_decision_point() and not session.decision_open():
            while True:
                try:
                    session.handle_reply(inbox.get_nowait(), now)
                except queue.Empty:
                    break
            session.open_decision_point(now)
        while session.decision_open() and not session.try_resolve(now):
            session.handle_reply(inbox.get(timeout=timeout), now)
        session.advance_tick()
    return session.finish()


def strip_cause(events):
    """イベントから由来(cause)を除いた複製。"""
    return [{k: v for k, v in ev.items() if k != "cause"} for ev in events]
