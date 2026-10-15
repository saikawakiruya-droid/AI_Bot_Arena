"""1tick の戦闘(攻撃先の選択・同時解決・撃破・移動)。

状態(ユニットの並び・基地HP)と乱数を受け取り、その場で更新して戦闘の記録の素を返す。
資金・行動・ログの書式は扱わない。攻撃の待ち値を tick の初めに1減らすのは呼び出し側(Arena)の役目。
"""
import random
from dataclasses import dataclass
from typing import Literal, Optional

from .rules import DAMAGE_SPREAD, LANE_LENGTH, UNITS


@dataclass
class UnitState:
    id: int
    owner: int
    type: str
    position: int
    hp: int
    attack_wait: int = 0
    origin: Optional[int] = None  # 生成元の行動番号(外へは出さない)


@dataclass(frozen=True)
class CombatRecord:
    """Arena がイベントと指標に変換する素。"""
    kind: Literal["hit", "base_hit", "death"]
    attacker: Optional[UnitState]  # hit/base_hit の攻撃者、death の撃破者
    target: Optional[UnitState]    # hit/death の対象ユニット
    target_player: int
    damage: int                    # 実ダメージ(death は 0)
    base_hp_after: Optional[int] = None  # base_hit のみ


def enemy_base_position(owner):
    return LANE_LENGTH if owner == 0 else 0


def roll_damage(attack, rng):
    s = int(attack * DAMAGE_SPREAD)
    return max(1, attack + rng.randint(-s, s))


def _nearest_enemy_in_range(u, units, rng_range):
    best = None
    for e in units:
        if e.owner == u.owner:
            continue
        d = abs(e.position - u.position)
        if d <= rng_range and (best is None or d < best[0] or (d == best[0] and e.id < best[1].id)):
            best = (d, e)
    return None if best is None else best[1]


def resolve_tick(units: list, base_hp: list, rng: random.Random) -> list:
    """1tick の攻撃・撃破・移動を計算する。

    units は ID 昇順。攻撃は開始時の状態で全員分を計画してから一括適用する(同時解決)。
    乱数は攻撃するユニットだけが ID 昇順に1回ずつ引く。撃破されたユニットは units から除く。
    記録の順は hit/base_hit(攻撃者のID順)→ death(ID順)。
    """
    # 1. 計画(開始時の状態だけを見る)
    plans = []        # (attacker, target or None, damage)
    stopped = set()   # 射程内に敵ユニットか敵の基地があるユニットの id
    for u in units:
        spec = UNITS[u.type]
        target = _nearest_enemy_in_range(u, units, spec.range)
        base_in_range = abs(enemy_base_position(u.owner) - u.position) <= spec.range
        if target is None and not base_in_range:
            continue
        stopped.add(u.id)
        if u.attack_wait > 0:
            continue
        plans.append((u, target, roll_damage(spec.attack, rng)))
        u.attack_wait = spec.attack_interval

    # 2. 一括適用
    records = []
    killer = {}
    for u, target, dmg in plans:
        if target is not None:
            real = min(dmg, max(target.hp, 0))
            target.hp -= real
            if real > 0 and target.hp <= 0:
                killer[target.id] = u
            records.append(CombatRecord("hit", u, target, target.owner, real))
        else:
            p = 1 - u.owner
            real = min(dmg, max(base_hp[p], 0))
            base_hp[p] -= real
            records.append(CombatRecord("base_hit", u, None, p, real, base_hp[p]))

    # 3. 撃破(ID順)
    dead = [u for u in units if u.hp <= 0]
    for u in dead:
        records.append(CombatRecord("death", killer.get(u.id), u, u.owner, 0))
    if dead:
        units[:] = [u for u in units if u.hp > 0]

    # 4. 移動(攻撃も停止もしないユニットだけ)
    _move([u for u in units if u.id not in stopped], units)
    return records


def _move(movers, units):
    """速さの分だけ1マスずつ全員同時に進める。陣営の順に依らず、敵を追い越さない。

    1マス進めるのは、前方(同じ位置を含む)の最も近い敵との距離が2以上のときだけ。
    向かい合う2体が同時に進んでも距離は0未満にならない(重なりで止まり、追い越さない)。
    敵の基地の位置は越えない。
    """
    remaining = {u.id: UNITS[u.type].speed for u in movers}
    active = list(movers)
    while active:
        steps = []
        for u in active:
            d = 1 if u.owner == 0 else -1
            limit = enemy_base_position(u.owner)
            gap = abs(limit - u.position)
            for e in units:
                if e.owner != u.owner and (e.position - u.position) * d >= 0:
                    gap = min(gap, abs(e.position - u.position) - 1)
            if gap >= 1:
                steps.append((u, d))
        if not steps:
            break
        for u, d in steps:
            u.position += d
            remaining[u.id] -= 1
        active = [u for u, _ in steps if remaining[u.id] > 0]
