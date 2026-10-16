"""tests/game-clash 共通の補助。

- import すると、契約・本物のエンジン・モック・ダミーエージェントのフォルダを sys.path に足す
- drive(): Match を手で回す(モックのテストと同じ試合ループ)
- fingerprint(): 試合結果の指紋(イベント・状態・サマリー・行動の SHA-256)
- RecordingBot: decide の呼び出し(観測)を記録し、決めた行動を返すボット
- Raider / Turtle: 本物のエンジンで実際に戦う方針(座標は陣営から見た向きで決める)
- mirror_cell() / mirror_unit() / mirror_building(): 左右反転の補助
- unit() / building() / board(): 小さな盤面(ユニット・建物の状態とシナリオ)の組み立て
- place_unit() / skirmish(): 本物の Arena に直接ユニットを置く・両陣営が戦う盤面を作る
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


class Raider:
    """兵舎を建て、兵士を訓練して前線へ出撃させる方針(行動はできる範囲だけ出す)。"""

    def __call__(self, obs):
        p, w = obs["player"], obs["map"]["width"]
        mine = {b["type"] for b in obs["my_buildings"]}
        if "barracks" not in mine:
            if obs["money"] >= 120:
                return {"action": "build", "building": "barracks", "x": 3 if p == 0 else w - 4, "y": 3}
            return dict(WAIT)
        for kind in ("archer", "soldier"):
            if obs["trained_units"][kind] > 0:
                return {"action": "deploy", "unit": kind, "x": w // 2 - 1 if p == 0 else w // 2, "y": 6}
        army = len(obs["my_units"]) + obs["trained"] + len(obs["training"])
        if army < 10 and len(obs["training"]) < 2 and obs["money"] >= 50:
            return {"action": "train", "unit": "archer" if obs["tick"] % 20 == 0 else "soldier"}
        return dict(WAIT)


class Turtle:
    """防衛塔と鉱山を前に建て、兵舎で弓兵を訓練して出撃させる方針(行動はできる範囲だけ出す)。"""

    def __call__(self, obs):
        p, w = obs["player"], obs["map"]["width"]

        def x(v):
            return v if p == 0 else w - 1 - v
        kinds = [b["type"] for b in obs["my_buildings"]]
        plan = (("tower", 6, 5, 100), ("mine", 2, 2, 80), ("barracks", 3, 9, 120), ("tower", 6, 8, 100))
        for i, (kind, bx, by, cost) in enumerate(plan):
            if kinds.count(kind) < sum(k[0] == kind for k in plan[:i + 1]):   # 計画のこの建物がまだ無い
                if obs["money"] >= cost:
                    return {"action": "build", "building": kind, "x": x(bx), "y": by}
                return dict(WAIT)
        if obs["trained_units"]["archer"] > 0:
            return {"action": "deploy", "unit": "archer", "x": x(7), "y": 6 + obs["tick"] % 3}
        army = len(obs["my_units"]) + obs["trained"] + len(obs["training"])
        if army < 10 and not obs["training"] and obs["money"] >= 50:
            return {"action": "train", "unit": "archer"}
        return dict(WAIT)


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


# --- 本物の Arena の盤面 ---

def place_unit(arena, owner, type, x, y, hp=None, origin=None):
    """Arena に直接ユニットを置く(出撃の範囲や訓練を通さない)。置いたユニットを返す。"""
    u = unit(arena.next_id, owner, type, x, y, hp=hp, origin=origin)
    arena.next_id += 1
    arena.units.append(u)
    return u


def skirmish(scenario="basic", provenance=False):
    """両陣営が防衛塔を建て、訓練済みのユニットを出撃させた直後の Arena(行動はすべて有効)。"""
    from clash_engine.arena import Arena
    a = Arena(scenario, provenance)
    a.money = [2000, 2000]
    for p, xs in ((0, (7, 6, 9, 8)), (1, (12, 13, 10, 11))):
        tower_x, wall_x, front_x, back_x = xs
        a.act(p, {"action": "build", "building": "tower", "x": tower_x, "y": 5})
        a.act(p, {"action": "build", "building": "mine", "x": wall_x, "y": 9})
        a.act(p, {"action": "build", "building": "wall", "x": tower_x, "y": 6})
        a.trained[p]["soldier"] = 3
        a.trained[p]["archer"] = 2
        for y in (4, 6, 8):
            a.act(p, {"action": "deploy", "unit": "soldier", "x": front_x, "y": y})
        for y in (5, 7):
            a.act(p, {"action": "deploy", "unit": "archer", "x": back_x, "y": y})
    assert all(r["valid"] for r in a.actions), a.actions
    return a
