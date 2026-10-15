"""既定のボットの登録表: 名前 -> (カタログ) -> ボット。

スクリプト型4種(rush・tank・eco・counter)は、どれも can_execute で実行できない行動を出さない
(出せる行動が無ければ待機)。ルール型の rule_sample は samples/rule_sample_ja.txt のルール文から作る。
各戦略の閾値は下の定数にまとめ、バランステストで確かめる。
"""
import pathlib

from .feasibility import can_execute
from .rule_bot import RuleBot
from .script_bot import ScriptBot

SAMPLE_PATH = pathlib.Path(__file__).resolve().parent / "samples" / "rule_sample_ja.txt"

WAIT = {"action": "wait"}

# 閾値(バランスの調整はここと rules.py の値だけで行う)
TANK_ARCHERS_PER_SHIELD = 1      # tank: 盾兵1体につき弓兵の数
ECO_DEFEND_FRACTION = 0.25       # eco: 敵が自陣からレーンのこの割合以内に来たら剣士で守る


def _spawn(unit):
    return {"action": "spawn", "unit": unit}


UPGRADE = {"action": "upgrade_income"}


def _first_feasible(candidates, obs, cat):
    """候補を順に見て、実行できる最初の行動(無ければ待機)。"""
    for a in candidates:
        if can_execute(a, obs, cat):
            return dict(a)
    return dict(WAIT)


def _count(units, kind):
    return sum(u.get("type") == kind for u in units)


def _home_distance(obs, cat, unit):
    """自陣の基地からの距離。"""
    lane = cat.get("lane_length", 100)
    return unit["position"] if obs.get("player", 0) == 0 else lane - unit["position"]


def _rush(cat):
    def decide(obs):
        return _first_feasible([_spawn("swordsman")], obs, cat)
    return decide


def _tank(cat):
    def decide(obs):
        mine = obs.get("my_units", [])
        shields, archers = _count(mine, "shield"), _count(mine, "archer")
        if archers >= shields * TANK_ARCHERS_PER_SHIELD:
            order = [_spawn("shield")]
        else:
            order = [_spawn("archer")]
        return _first_feasible(order, obs, cat)
    return decide


def _eco(cat):
    def decide(obs):
        lane = cat.get("lane_length", 100)
        near = [e for e in obs.get("enemy_units", []) if _home_distance(obs, cat, e) <= lane * ECO_DEFEND_FRACTION]
        if near:
            return _first_feasible([_spawn("swordsman")], obs, cat)
        cap = cat.get("upgrade_income", {}).get("cap")
        if cap is not None and obs.get("income", 0) < cap:
            # 収入が上限になるまでは収入アップだけを待つ(資金を溜める)
            return _first_feasible([UPGRADE], obs, cat)
        mine = obs.get("my_units", [])
        if _count(mine, "shield") <= _count(mine, "archer"):
            order = [_spawn("shield")]
        else:
            order = [_spawn("archer")]
        return _first_feasible(order, obs, cat)
    return decide


def _counter(cat):
    def decide(obs):
        enemy = obs.get("enemy_units", [])
        if not enemy:
            return _first_feasible([UPGRADE, _spawn("swordsman")], obs, cat)
        n = {k: _count(enemy, k) for k in ("swordsman", "shield", "archer")}
        top = max(n, key=lambda k: (n[k], k))
        answer = {"shield": "archer", "archer": "swordsman", "swordsman": "shield"}[top]
        return _first_feasible([_spawn(answer)], obs, cat)
    return decide


def _script(name, factory):
    return lambda cat: ScriptBot(factory(cat), name=name)


def _rule_sample(cat):
    with open(SAMPLE_PATH, encoding="utf-8-sig") as f:
        return RuleBot.from_text(f.read(), catalog=cat, name="rule_sample")


PRESETS = {
    "rush": _script("rush", _rush),
    "tank": _script("tank", _tank),
    "eco": _script("eco", _eco),
    "counter": _script("counter", _counter),
    "rule_sample": _rule_sample,
}


def make_preset(name, catalog):
    """名前とカタログから既定のボットを作る。無い名前は選べる名前つきの ValueError。"""
    try:
        factory = PRESETS[name]
    except (KeyError, TypeError):
        raise ValueError(f"既定のボット {name!r} はありません。選べるボット: {', '.join(PRESETS)}") from None
    return factory(catalog)
