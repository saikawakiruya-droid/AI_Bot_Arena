"""既定のボットの登録表: 名前 -> (カタログ) -> ボット(要件 15.1, 15.2、設計 Presets)。

スクリプト型4種(rush・turtle・eco・balanced)は、どれも can_execute で実行できない行動を出さない
(出せる行動が無ければ待機)。盤面の大きさは観測から読み、座標は陣営から見た座標(自陣の端が x=0)で
計算して、後手では左右を反転する。状態は持たず、乱数も使わない(決定的)。
ルール型の rule_sample は samples/rule_sample_ja.txt のルール文から作る。
各戦略の閾値は下の定数にまとめ、バランステストで確かめる(調整はここと rules.py の値だけで行う)。
"""
import copy
import pathlib

from .feasibility import can_execute
from .rule_bot import RuleBot
from .script_bot import ScriptBot

SAMPLE_PATH = pathlib.Path(__file__).resolve().parent / "samples" / "rule_sample_ja.txt"

WAIT = {"action": "wait"}

# --- 閾値 ---
RUSH_WAVE = 2                # rush: 訓練済みの兵士がこの数たまったら出撃を始める
RUSH_MINE_MONEY = 160        # rush: 兵舎があり資金がこれ以上なら鉱山を1つ建てる
TURTLE_WAVE = 8              # turtle: 訓練済みの弓兵がこの数たまったら一斉に出撃する
TURTLE_ATTACK_TICK = 250     # turtle: タウンホールが最大レベルでなくても、この tick 以降は攻めの準備に入る
TURTLE_WALLS = 6             # turtle: タウンホールの前に並べる壁の数
ECO_ATTACK_TICK = 220        # eco: この tick 以降(またはタウンホールが最大レベル)は兵舎を建てて攻める
ECO_WAVE = 8                 # eco: 訓練済みの数がこれだけたまったら大きな波で出撃する
BALANCED_WAVE = 4            # balanced: 訓練済みの数がこれだけたまったら出撃する
BALANCED_DEFEND_DEPTH = 0.3  # balanced: 敵ユニットが自陣の端から盤面の幅のこの割合以内に来たら迎撃する


# --- 陣営から見た座標の補助 ---

class _Side:
    """観測とカタログから、陣営から見た座標・範囲・空きを計算する。"""

    def __init__(self, obs, cat):
        self.obs = obs
        self.player = obs.get("player", 0)
        m = obs.get("map") if isinstance(obs.get("map"), dict) else {}
        cm = cat.get("map") if isinstance(cat.get("map"), dict) else {}
        self.width = m.get("width") or cm.get("width") or 20
        self.height = m.get("height") or cm.get("height") or 12
        self.mid = self.height // 2
        cat_w = cm.get("width") or self.width
        rng = (cat.get("build_x_range") or [[0, self.width * 2 // 5 - 1]])[0]
        self.depth = max(1, (rng[1] + 1) * self.width // cat_w)   # 建設範囲の幅
        self.half = self.width // 2                              # 出撃範囲の幅
        self.cat = cat
        if self.width != cat_w:
            # カタログと盤面の大きさが違う(別のシナリオのカタログ)ときは、範囲を盤面に合わせた写しで判定する
            self.cat = copy.deepcopy(cat)
            w = self.width
            self.cat["map"] = {"width": w, "height": self.height}
            self.cat["build_x_range"] = [[0, self.depth - 1], [w - self.depth, w - 1]]
            self.cat["deploy_x_range"] = [[0, self.half - 1], [self.half, w - 1]]
        self.taken = {(b.get("x"), b.get("y")) for side in ("my_buildings", "enemy_buildings")
                      for b in obs.get(side, []) if isinstance(b, dict)}
        self.taken |= {tuple(c) for c in (m.get("obstacles") or []) if isinstance(c, list) and len(c) == 2}

    def x(self, own_x):
        """陣営から見た x(自陣の端が 0)を盤面の x にする。"""
        return own_x if self.player == 0 else self.width - 1 - own_x

    def own_x(self, x):
        return x if self.player == 0 else self.width - 1 - x

    def y(self, dy):
        """中央の行からのずれ dy を盤面の y にする(盤面の内側に収める)。"""
        return min(self.height - 1, max(0, self.mid + dy))

    def free(self, own_x, dy):
        return (self.x(own_x), self.y(dy)) not in self.taken

    def mine(self, kind):
        return [b for b in self.obs.get("my_buildings", []) if b.get("type") == kind]

    def count(self, kind):
        return len(self.mine(kind))

    def trained(self, unit=None):
        t = self.obs.get("trained_units") or {}
        return sum(t.values()) if unit is None else t.get(unit, 0)

    def army(self):
        return len(self.obs.get("my_units", [])) + self.trained() + len(self.obs.get("training", []))

    def th_level(self):
        th = self.mine("town_hall")
        return th[0].get("level", 1) if th else 1

    def max_level(self):
        return (self.cat.get("upgrade") or {}).get("max_level", 3)

    # 行動の候補
    def build(self, kind, own_x, dys):
        """建設の候補(資金・建物数の上限・空きで明らかに建てられないものは先に除く。最終判定は can_execute)。"""
        cost = ((self.cat.get("buildings") or {}).get(kind) or {}).get("cost") or 0
        if self.obs.get("money", 0) < cost:
            return []
        levels = (self.cat.get("town_hall") or {}).get("levels") or []
        if 1 <= self.th_level() <= len(levels):
            limit = (levels[self.th_level() - 1].get("limits") or {}).get(kind)
            if limit is not None and self.count(kind) >= limit:
                return []
        x = self.x(own_x)
        cells = dict.fromkeys(self.y(dy) for dy in dys)   # 重なりを除き、順を保つ
        return [{"action": "build", "building": kind, "x": x, "y": y} for y in cells if (x, y) not in self.taken]

    def deploy(self, unit, own_x, dys):
        return [{"action": "deploy", "unit": unit, "x": self.x(own_x), "y": self.y(dy)} for dy in dys]

    def upgrade(self, building):
        return {"action": "upgrade", "building_id": building["id"]}

    def first_feasible(self, candidates):
        """候補を順に見て、実行できる最初の行動(無ければ待機)。"""
        for a in candidates:
            if can_execute(a, self.obs, self.cat):
                return dict(a)
        return dict(WAIT)


# 中央の行に近い順のずれ
_AROUND = (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5)


def _train(unit):
    return {"action": "train", "unit": unit}


def _front_deploy(s, unit):
    """出撃範囲の最前列(中央の行に近い順)に出撃する候補。"""
    return s.deploy(unit, s.half - 1, _AROUND) + s.deploy(unit, s.half - 2, _AROUND)


def _launching(s, wave):
    """出撃を始める・続けるか: 訓練済みが wave 以上、または出撃済みのユニットが残っている間は出し切る。"""
    n = s.trained()
    return n >= wave or (n > 0 and len(s.obs.get("my_units", [])) > 0)


def _deploy_all(s, units):
    out = []
    for u in units:
        if s.trained(u) > 0:
            out += _front_deploy(s, u)
    return out


# --- スクリプト型の戦略 ---

def _rush(cat):
    """兵舎を建設範囲の最前列に1つ建て、兵士を訓練し続け、出撃範囲の最前列から波状に出撃させる。余れば鉱山1つ。"""
    def decide(obs):
        s = _Side(obs, cat)
        cands = []
        if s.count("barracks") == 0:
            cands += s.build("barracks", s.depth - 1, _AROUND)
        if _launching(s, RUSH_WAVE):
            cands += _deploy_all(s, ("soldier",))
        cands.append(_train("soldier"))
        if s.count("barracks") > 0 and s.count("mine") == 0 and obs.get("money", 0) >= RUSH_MINE_MONEY:
            cands += s.build("mine", 0, (-2, 2, -3, 3))
        return s.first_feasible(cands)
    return decide


def _turtle(cat):
    """鉱山を上限まで、タウンホールのまわりに防衛塔と壁、タウンホールの強化。
    最大レベル(または一定の tick)になったら兵舎を建て、弓兵を上限まで貯めて一斉に出撃させる。"""
    def decide(obs):
        s = _Side(obs, cat)
        tick = obs.get("tick", 0)
        attacking = s.th_level() >= s.max_level() or tick >= TURTLE_ATTACK_TICK
        cands = []
        if s.count("barracks") > 0 and _launching(s, TURTLE_WAVE):
            cands += _deploy_all(s, ("archer", "soldier"))
        cands += s.build("tower", 3, (-1, 1, -3, 3, 0))
        cands += s.build("mine", 0, (-2, 2, -3, 3, -4, 4))
        if s.count("wall") < TURTLE_WALLS:
            cands += s.build("wall", 5, (0, -1, 1, -2, 2, -3, 3))
        th = s.mine("town_hall")
        if th and not attacking:
            cands.append(s.upgrade(th[0]))
        if attacking:
            if s.count("barracks") == 0:
                cands += s.build("barracks", 2, (-4, 4, -5, 5))
            cands.append(_train("archer"))
        return s.first_feasible(cands)
    return decide


def _eco(cat):
    """鉱山を上限まで建てて強化し、タウンホールを強化して鉱山を増やしてから、兵舎2つで兵士と弓兵の大きな波で攻める。"""
    def decide(obs):
        s = _Side(obs, cat)
        tick = obs.get("tick", 0)
        attacking = s.th_level() >= s.max_level() or tick >= ECO_ATTACK_TICK
        cands = []
        if attacking:
            if _launching(s, ECO_WAVE):
                cands += _deploy_all(s, ("soldier", "archer"))
            cands += s.build("barracks", 4, (-3, 3, -4, 4))
            if s.count("barracks") > 0:
                soldiers = len([u for u in obs.get("my_units", []) if u.get("type") == "soldier"]) + s.trained("soldier")
                archers = len([u for u in obs.get("my_units", []) if u.get("type") == "archer"]) + s.trained("archer")
                cands.append(_train("soldier" if soldiers <= archers else "archer"))
        cands += s.build("mine", 0, (-2, 2, -3, 3, -4, 4, -5, 5))
        cands += [s.upgrade(m) for m in s.mine("mine")]
        th = s.mine("town_hall")
        if th:
            cands.append(s.upgrade(th[0]))
        return s.first_feasible(cands)
    return decide


def _balanced(cat):
    """鉱山・兵舎・防衛塔を1つずつ、兵士と弓兵を 1:1 で訓練し、一定数たまったら出撃。自陣に来た敵は迎撃する。"""
    def decide(obs):
        s = _Side(obs, cat)
        cands = []
        near = [e for e in obs.get("enemy_units", [])
                if s.own_x(e.get("x", 0)) < s.width * BALANCED_DEFEND_DEPTH]
        if near and s.trained() > 0:
            e = min(near, key=lambda e: (s.own_x(e["x"]), e["y"], e["id"]))
            ex = min(s.half - 1, max(0, s.own_x(e["x"]) - 2))
            dy = e["y"] - s.mid
            for u in ("soldier", "archer"):
                if s.trained(u) > 0:
                    cands += s.deploy(u, ex, [dy + d for d in _AROUND])
        if s.count("mine") == 0:
            cands += s.build("mine", 0, (-2, 2, -3, 3))
        if s.count("barracks") == 0:
            cands += s.build("barracks", 3, (-3, 3, -4, 4))
        if s.count("tower") == 0:
            cands += s.build("tower", 3, (0, -1, 1))
        if _launching(s, BALANCED_WAVE):
            cands += _deploy_all(s, ("soldier", "archer"))
        soldiers = len([u for u in obs.get("my_units", []) if u.get("type") == "soldier"]) + s.trained("soldier")
        archers = len([u for u in obs.get("my_units", []) if u.get("type") == "archer"]) + s.trained("archer")
        cands.append(_train("soldier" if soldiers <= archers else "archer"))
        return s.first_feasible(cands)
    return decide


def _script(name, factory):
    return lambda cat: ScriptBot(factory(cat), name=name)


def _rule_sample(cat):
    with open(SAMPLE_PATH, encoding="utf-8-sig") as f:
        return RuleBot.from_text(f.read(), catalog=cat, name="rule_sample")


PRESETS = {
    "rush": _script("rush", _rush),
    "turtle": _script("turtle", _turtle),
    "eco": _script("eco", _eco),
    "balanced": _script("balanced", _balanced),
    "rule_sample": _rule_sample,
}


def make_preset(name, catalog):
    """名前とカタログから既定のボットを作る。無い名前は選べる名前つきの ValueError。"""
    try:
        factory = PRESETS[name]
    except (KeyError, TypeError):
        raise ValueError(f"既定のボット {name!r} はありません。選べるボット: {', '.join(PRESETS)}") from None
    return factory(catalog)
