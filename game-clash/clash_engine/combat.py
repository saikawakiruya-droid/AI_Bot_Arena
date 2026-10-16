"""1tick の戦闘と移動(要件 5.1〜5.7, 6.1〜6.5, 8.1, 11.2、設計 Combat)。

状態(ユニットと建物の並び・シナリオ・マップの版)と乱数を受け取り、その場で更新して戦闘の記録の素を返す。
資金・行動・ログの書式は扱わない。待ちの減少は tick の初めに呼び出し側が tick_waits で行う。

ユニットの行動(tick 開始時の状態で決める。上から最初に当てはまるもの):
  1. 射程内に敵ユニットがいる → 最も近いものを攻撃(待ち中なら止まるだけ)
  2. 建物の目標(無ければ選ぶ)が射程内 → 目標を攻撃
  3. 経路の次のマスに敵の建物がある → その建物を攻撃(壁を壊す)
  4. それ以外 → 移動の待ちが 0 なら経路の次のマスへ進む(経路が無ければ止まる)
同点は (距離, tie_key(自分の陣営), ID) の小さい方。攻撃は全員分を計画してから一括で適用する(同時解決)。
"""
import math
import random
from dataclasses import dataclass
from typing import Literal, Optional, Protocol

from . import grid, rules
from .pathfinding import find_path
from .rules import Scenario
from .state import Cell, UnitState


@dataclass(frozen=True)
class CombatRecord:
    """Arena がイベントと指標に変える素。death・destroyed の attacker_* は撃破者・破壊者。"""
    kind: Literal["hit", "death", "destroyed"]
    attacker_id: Optional[int]
    attacker_owner: Optional[int]
    attacker_kind: Optional[Literal["unit", "building"]]
    attacker_type: Optional[str]
    attacker_origin: Optional[int]
    target_id: int
    target_owner: int
    target_kind: Literal["unit", "building"]
    target_type: str
    damage: int                      # 実ダメージ(death・destroyed は 0)


class World(Protocol):
    scenario: Scenario
    units: list
    buildings: list
    map_version: int


def roll_damage(attack, rng):
    """攻撃力 ± floor(攻撃力 × DAMAGE_SPREAD) の一様整数(最小1)。乱数を1回引く。"""
    s = int(attack * rules.DAMAGE_SPREAD)
    return max(1, attack + rng.randint(-s, s))


def tick_waits(world):
    """攻撃と移動の待ちを1減らす(0 未満にしない)。tick の初めに呼ぶ。"""
    for u in world.units:
        u.attack_wait = max(0, u.attack_wait - 1)
        u.move_wait = max(0, u.move_wait - 1)
    for b in world.buildings:
        b.attack_wait = max(0, b.attack_wait - 1)


def _dist(a, b):
    return abs(a.x - b.x) + abs(a.y - b.y)


def _neighbor_order(owner):
    """陣営から見た 前・上・下・後 の (dx, dy)。"""
    fwd = 1 if owner == 0 else -1
    return ((fwd, 0), (0, -1), (0, 1), (-fwd, 0))


def _nearest(src, owner, candidates, width):
    return min(candidates, key=lambda c: (_dist(src, c), grid.tie_key(width, owner, (c.x, c.y)), c.id), default=None)


def _kind(obj):
    return "unit" if isinstance(obj, UnitState) else "building"


def _attack_of(obj):
    if isinstance(obj, UnitState):
        return rules.UNITS[obj.type].attack
    return rules.BUILDINGS[obj.type].levels[obj.level - 1].attack


def _choose_building_target(u, enemy_buildings, width):
    """目標を保ち、壊れていれば選び直す。prefers の種類が残っていればその中から、無ければ壁以外から。"""
    by_id = {b.id: b for b in enemy_buildings}
    if u.target_id in by_id:
        return by_id[u.target_id]
    cands = [b for b in enemy_buildings if b.type != "wall"]
    prefers = rules.UNITS[u.type].prefers
    preferred = [b for b in cands if b.type == prefers]
    target = _nearest(u, u.owner, preferred or cands, width)
    new_id = None if target is None else target.id
    if new_id != u.target_id:
        u.target_id = new_id
        u.path, u.path_version = None, -1
    return target


def _step_cost_fn(world, owner, obstacles):
    cost = {}
    for b in world.buildings:
        if b.owner != owner:
            hp = rules.BUILDINGS[b.type].levels[b.level - 1].hp
            cost[(b.x, b.y)] = 1 + math.ceil(hp / rules.BREAK_HP_PER_STEP)

    def step_cost(cell: Cell):
        if cell in obstacles:
            return None
        return cost.get(cell, 1)
    return step_cost


def _ensure_path(u, target, world, obstacles, cost_fns):
    """目標かマップの版が変わったときだけ経路を作り直す(経路が無いときは None を保つ)。"""
    if u.path_version == world.map_version:
        return u.path
    if u.owner not in cost_fns:
        cost_fns[u.owner] = _step_cost_fn(world, u.owner, obstacles)
    sc = world.scenario
    u.path = find_path(sc.width, sc.height, (u.x, u.y), (target.x, target.y), rules.UNITS[u.type].range,
                       cost_fns[u.owner], _neighbor_order(u.owner))
    u.path_version = world.map_version
    return u.path


def resolve_tick(world, rng: random.Random) -> list:
    """1tick の攻撃・撃破・破壊・移動を計算する。

    units・buildings は ID 昇順。乱数は攻撃する者だけが ID 昇順に1回ずつ引く。
    記録の順は hit(攻撃者の ID 順)→ death(ID 順)→ destroyed(ID 順)。
    """
    sc = world.scenario
    width = sc.width
    obstacles = grid.all_obstacles(sc)
    cost_fns = {}
    alive_buildings = [b for b in world.buildings if b.hp > 0]
    building_at = {(b.x, b.y): b for b in alive_buildings}

    # 1. 計画(tick 開始時の状態だけを見る)
    intents = []      # (攻撃者, 対象)(待ち中を含む)
    movers = []       # 移動する候補(攻撃も止まる理由も無いユニット)
    for u in world.units:
        spec = rules.UNITS[u.type]
        foes = [e for e in world.units if e.owner != u.owner and _dist(u, e) <= spec.range]
        target = _nearest(u, u.owner, foes, width)
        if target is None:
            enemy_buildings = [b for b in alive_buildings if b.owner != u.owner]
            goal = _choose_building_target(u, enemy_buildings, width)
            if goal is None:
                continue
            if _dist(u, goal) <= spec.range:
                target = goal
            else:
                path = _ensure_path(u, goal, world, obstacles, cost_fns)
                if not path:
                    continue
                blocker = building_at.get(path[0])
                if blocker is not None and blocker.owner != u.owner:
                    target = blocker
                else:
                    movers.append(u)
                    continue
        intents.append((u, target))
    for b in alive_buildings:
        if b.type != "tower":
            continue
        reach = rules.BUILDINGS[b.type].range
        foes = [e for e in world.units if e.owner != b.owner and _dist(b, e) <= reach]
        target = _nearest(b, b.owner, foes, width)
        if target is not None:
            intents.append((b, target))

    plans = []
    for attacker, target in sorted(intents, key=lambda it: it[0].id):
        if attacker.attack_wait > 0:
            continue
        plans.append((attacker, target, roll_damage(_attack_of(attacker), rng)))
        attacker.attack_wait = (rules.UNITS[attacker.type].attack_interval if isinstance(attacker, UnitState)
                                else rules.BUILDINGS[attacker.type].attack_interval)

    # 2. 一括適用(実ダメージは適用時点の残りHPまで)
    records = []
    killer = {}
    for attacker, target, dmg in plans:
        real = min(dmg, max(target.hp, 0))
        target.hp -= real
        if real > 0 and target.hp <= 0:
            killer[(_kind(target), target.id)] = attacker
        records.append(_record("hit", attacker, target, real))

    # 3. 撃破と破壊(ID 順)。タウンホールは HP 0 で残す
    dead = [u for u in world.units if u.hp <= 0]
    for u in dead:
        records.append(_record("death", killer.get(("unit", u.id)), u, 0))
    if dead:
        world.units[:] = [u for u in world.units if u.hp > 0]
    broken = [b for b in world.buildings if ("building", b.id) in killer]
    for b in broken:
        records.append(_record("destroyed", killer[("building", b.id)], b, 0))
    if broken:
        world.buildings[:] = [b for b in world.buildings if b.hp > 0 or b.type == "town_hall"]
        world.map_version += 1

    # 4. 移動(攻撃も止まる理由も無く、移動の待ちが 0 のユニットが経路の次のマスへ)
    alive_ids = {u.id for u in world.units}
    for u in movers:
        if u.id not in alive_ids or u.move_wait > 0:
            continue
        (u.x, u.y), u.path = u.path[0], u.path[1:]
        u.move_wait = rules.UNITS[u.type].move_every
    return records


def _record(kind, attacker, target, damage):
    if attacker is None:
        a = (None, None, None, None, None)
    else:
        a = (attacker.id, attacker.owner, _kind(attacker), attacker.type, attacker.origin)
    return CombatRecord(kind, *a, target_id=target.id, target_owner=target.owner, target_kind=_kind(target),
                        target_type=target.type, damage=damage)

