"""tests/game-battlecats 共通の補助。

- import すると、契約・本物のエンジン・モック・ダミーエージェントのフォルダを sys.path に足す
- drive(): Match を手で回す(モックのテストと同じ試合ループ)
- fingerprint(): 試合結果の指紋(イベント・状態・サマリー・行動の SHA-256)
- RecordingBot: decide の呼び出し(観測)を記録し、決めた行動を返すボット
- run_arena(): Arena を直接回す(判断点で両陣営の方針を適用 → step、最後に close)
"""
import copy
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in ("arena-interface", "game-battlecats", "game-battlecats/mock", "agent-loop/mock"):
    _s = str(ROOT / _p)
    if _s not in sys.path:
        sys.path.insert(0, _s)

WAIT = {"action": "wait"}


def fingerprint(r):
    return hashlib.sha256(json.dumps([r.events, r.states, r.summary, r.actions], sort_keys=True).encode()).hexdigest()


def drive(m, bots):
    """Match を手で回す: 判断点ごとに両陣営の観測 → 陣営0,1 の順に適用 → 1tick 進める。"""
    while not m.finished():
        if m.at_decision_point():
            obs = [m.observe(0), m.observe(1)]
            for p in (0, 1):
                m.open_decision(p)
                try:
                    action = bots[p].decide(obs[p])
                except Exception as e:
                    m.record_bot_error(p, e)
                    action = WAIT
                m.apply(p, action)
        m.advance()
    return m.finish()


class RecordingBot:
    """呼び出しを記録するボット。policy(観測 → 行動)が無ければ待機する。

    calls には decide に渡された観測の複製が呼び出し順に入る。
    """

    def __init__(self, policy=None):
        self.policy = policy
        self.calls = []

    def decide(self, obs):
        self.calls.append(copy.deepcopy(obs))
        return self.policy(obs) if self.policy is not None else dict(WAIT)


def run_arena(a, policies):
    """Arena を直接回す。policies は観測 → 行動の関数2つ。終了時に close して サマリーを返す。"""
    while not a.finished():
        if a.tick % a.sc.interval == 0:
            obs = [a.observe(0), a.observe(1)]
            for p in (0, 1):
                a.act(p, policies[p](obs[p]))
        a.step()
    return a.close(a.end_reason())
