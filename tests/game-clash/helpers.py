"""tests/game-clash 共通の補助。

- import すると、契約・本物のエンジン・モック・ダミーエージェントのフォルダを sys.path に足す
- drive(): Match を手で回す(モックのテストと同じ試合ループ)
- fingerprint(): 試合結果の指紋(イベント・状態・サマリー・行動の SHA-256)
- RecordingBot: decide の呼び出し(観測)を記録し、決めた行動を返すボット
- mirror_cell() / mirror_unit() / mirror_building(): 左右反転の補助
- unit() / building() / board(): 小さな盤面(ユニット・建物の状態とシナリオ)の組み立て
"""
import copy
import dataclasses
import hashlib
import json
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in ("arena-interface", "game-clash", "game-clash/mock", "agent-loop/mock"):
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


# --- 左右反転 ---

def mirror_cell(width, cell):
    """マス (x, y) を左右反転する(x → W - 1 - x)。"""
    x, y = cell
    return (width - 1 - x, y)


def mirror_unit(width, u):
    """ユニットの状態を左右反転した複製(陣営も入れ替える。経路があればそれも反転)。"""
    path = None if u.path is None else [mirror_cell(width, c) for c in u.path]
    return dataclasses.replace(u, owner=1 - u.owner, x=width - 1 - u.x, path=path)


def mirror_building(width, b):
    """建物の状態を左右反転した複製(陣営も入れ替える)。"""
    return dataclasses.replace(b, owner=1 - b.owner, x=width - 1 - b.x)


# --- 小さな盤面の組み立て ---

def unit(id, owner, type, x, y, hp=None, **kw):
    """ユニットの状態。hp を省くとルールの最大HP。"""
    from clash_engine import rules
    from clash_engine.state import UnitState
    if hp is None:
        hp = rules.UNITS[type].hp
    return UnitState(id=id, owner=owner, type=type, x=x, y=y, hp=hp, **kw)


def building(id, owner, type, x, y, level=1, hp=None, **kw):
    """建物の状態。hp を省くとそのレベルの最大HP。"""
    from clash_engine import rules
    from clash_engine.state import BuildingState
    if hp is None:
        hp = rules.BUILDINGS[type].levels[level - 1].hp
    return BuildingState(id=id, owner=owner, type=type, x=x, y=y, hp=hp, level=level, **kw)


def board(scenario="basic", units=(), buildings=(), map_version=0, **scenario_changes):
    """戦闘などに渡す小さな盤面(scenario・units・buildings・map_version を持つ)。

    units・buildings は ID 昇順に並べる。scenario_changes はシナリオの項目の上書き(width=8 など)。
    """
    from clash_engine import rules
    sc = rules.resolve_scenario(scenario)
    if scenario_changes:
        sc = dataclasses.replace(sc, **scenario_changes)
    return types.SimpleNamespace(
        scenario=sc,
        units=sorted(units, key=lambda u: u.id),
        buildings=sorted(buildings, key=lambda b: b.id),
        map_version=map_version,
    )
