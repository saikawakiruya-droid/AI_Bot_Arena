"""盤面の状態の値の型(Economy・Combat・Arena が共有する)。計算は持たない。"""
from dataclasses import dataclass

Cell = tuple[int, int]


@dataclass
class UnitState:
    id: int
    owner: int
    type: str
    x: int
    y: int
    hp: int
    attack_wait: int = 0
    move_wait: int = 0
    target_id: int | None = None
    path: list[Cell] | None = None
    path_version: int = -1
    origin: int | None = None        # 生成元(出撃)の行動番号


@dataclass
class BuildingState:
    id: int
    owner: int
    type: str
    x: int
    y: int
    hp: int
    level: int = 1
    attack_wait: int = 0
    origin: int | None = None        # 建設の行動番号(初期のタウンホールは None)
