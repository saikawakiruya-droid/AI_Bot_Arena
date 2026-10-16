"""経済: 収入・資金の上限・訓練の列・タウンホールのレベルによる上限(要件 3.3, 3.6, 4.1, 4.2, 4.4、設計 Economy)。

値はすべて rules の定数から読む。資金・行動・ログの書式は扱わない(Arena が使う)。
HP が 0 以下の建物は「残っていない」とみなす(タウンホール以外は戦闘で取り除かれる)。
"""
from collections.abc import Iterable
from dataclasses import dataclass, field

from . import rules
from .state import BuildingState


def _alive(buildings: Iterable[BuildingState], kind: str):
    return (b for b in buildings if b.type == kind and b.hp > 0)


def _level_spec(b: BuildingState) -> rules.BuildingLevel:
    return rules.BUILDINGS[b.type].levels[b.level - 1]


def income_of(buildings_of_player: Iterable[BuildingState]) -> int:
    """1回の収入で加わる額 = 基本の収入 + 残っている鉱山のレベルごとの生産量の合計。"""
    return rules.START_INCOME + sum(_level_spec(b).income for b in _alive(buildings_of_player, "mine"))


def money_cap_of(town_hall_level: int) -> int:
    return rules.TOWN_HALL_LEVELS[town_hall_level - 1].money_cap


def army_cap_of(town_hall_level: int) -> int:
    """出撃中 + 訓練済み + 訓練中のユニット数の上限。"""
    return rules.TOWN_HALL_LEVELS[town_hall_level - 1].army_cap


def building_limit_of(town_hall_level: int, kind: str) -> int:
    return rules.TOWN_HALL_LEVELS[town_hall_level - 1].limits[kind]


def apply_income(money: int, amount: int, town_hall_level: int) -> int:
    """収入を加えた資金。増加はタウンホールのレベルの上限で止まり、すでに上限以上なら変えない。

    実際に増えた額は「戻り値 − money」(指標に渡す)。支出は上限と無関係。
    """
    cap = money_cap_of(town_hall_level)
    if money >= cap:
        return money
    return min(cap, money + amount)


def training_slots_of(buildings_of_player: Iterable[BuildingState]) -> int:
    """訓練の並行数 = 残っている兵舎のレベルごとの slots の合計(兵舎が無ければ 0)。"""
    return sum(_level_spec(b).slots for b in _alive(buildings_of_player, "barracks"))


@dataclass
class TrainingEntry:
    unit: str
    remaining: int
    origin: int | None               # 訓練の行動番号(外へは出さない)


@dataclass
class TrainingQueue:
    """訓練中の列(先入れ先出し)。"""
    entries: list[TrainingEntry] = field(default_factory=list)

    def push(self, unit: str, origin: int | None) -> None:
        self.entries.append(TrainingEntry(unit, rules.UNITS[unit].train_time, origin))

    def advance(self, slots: int) -> list[TrainingEntry]:
        """先頭 slots 件の remaining を1減らし、0 になったものを列の順に取り出して返す。

        slots が 0(兵舎が無い)なら何も進めず、進み具合を保つ。
        """
        for e in self.entries[:max(slots, 0)]:
            e.remaining -= 1
        done = [e for e in self.entries if e.remaining <= 0]
        if done:
            self.entries = [e for e in self.entries if e.remaining > 0]
        return done

    def counts(self) -> dict[str, int]:
        """ユニット種類ごとの訓練中の数(全種類のキー)。"""
        out = dict.fromkeys(rules.UNITS, 0)
        for e in self.entries:
            out[e.unit] += 1
        return out

    def __len__(self) -> int:
        return len(self.entries)
