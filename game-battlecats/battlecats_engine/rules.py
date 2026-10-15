"""ルールの値の唯一の出どころ(ユニット性能・経済・レーン・乱数の幅・シナリオ)と catalog()。

行動の判定・戦闘・カタログはすべてここの定数を参照する(値を重複して定義しない)。
バランスの調整はこのファイルの値の変更だけで行う。
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class UnitSpec:
    cost: int
    hp: int
    attack: int
    range: int
    attack_interval: int
    speed: int
    spawn_cooldown: int


# キーは契約の UNITS["battlecats"] と同じ3種
UNITS = {
    "swordsman": UnitSpec(cost=50, hp=100, attack=15, range=1, attack_interval=2, speed=2, spawn_cooldown=10),
    "shield": UnitSpec(cost=100, hp=300, attack=8, range=1, attack_interval=3, speed=1, spawn_cooldown=20),
    "archer": UnitSpec(cost=150, hp=70, attack=18, range=7, attack_interval=3, speed=1, spawn_cooldown=25),
}

# 経済
START_INCOME = 10          # 開始時の収入
INCOME_EVERY = 5           # 収入を加算する間隔(tick)
MONEY_CAP = 1000           # 収入の加算で到達できる資金の上限
UPGRADE_INCOME_COST = 200  # 収入アップの費用
UPGRADE_INCOME_STEP = 5    # 収入アップ1回の増分
INCOME_CAP = 30            # 収入の上限
UNIT_LIMIT = 30            # 陣営ごとのユニット数の上限

# レーン: 先手の基地は位置 0、後手の基地は位置 LANE_LENGTH。
# 召喚位置は先手 SPAWN_OFFSET + ずれ、後手 LANE_LENGTH - SPAWN_OFFSET - ずれ(ずれ 0〜SPAWN_JITTER)
LANE_LENGTH = 100
SPAWN_OFFSET = 3
SPAWN_JITTER = 2

# 乱数: ダメージ = attack + 一様整数[-floor(attack*DAMAGE_SPREAD), +floor(attack*DAMAGE_SPREAD)](最小1)
DAMAGE_SPREAD = 0.2


@dataclass
class Scenario:
    """モックと同じ項目名(dataclasses.replace で複製できる)。"""
    name: str
    seed: int = 1
    max_ticks: int = 600
    interval: int = 5
    state_interval: int = 10
    start_money: int = 150
    base_hp: int = 1000


SCENARIOS = {
    "basic": Scenario("basic", seed=1, max_ticks=600),
    "short": Scenario("short", seed=2, max_ticks=20),
    "decisive": Scenario("decisive", seed=3, max_ticks=600, base_hp=300),
}


def resolve_scenario(scenario):
    """シナリオ名または Scenario を Scenario にする。無い名前は選べる名前つきの ValueError。"""
    if isinstance(scenario, Scenario):
        return scenario
    try:
        return SCENARIOS[scenario]
    except (KeyError, TypeError):
        raise ValueError(f"シナリオ {scenario!r} はありません。選べるシナリオ: {', '.join(SCENARIOS)}") from None


def catalog(scenario="basic"):
    """ルールの値の公開窓口。値はすべて行動の判定・戦闘と同じ定数から作る。毎回新しい辞書を返す。"""
    sc = resolve_scenario(scenario)
    return {
        "game": "battlecats",
        "money_cap": MONEY_CAP,
        "income_every": INCOME_EVERY,
        "max_ticks": sc.max_ticks,
        "interval": sc.interval,
        "state_interval": sc.state_interval,
        "units": {
            name: {
                "cost": u.cost,
                "hp": u.hp,
                "speed": u.speed,
                "base_damage": u.attack,
                "attack": u.attack,
                "range": u.range,
                "attack_interval": u.attack_interval,
                "spawn_cooldown": u.spawn_cooldown,
            }
            for name, u in UNITS.items()
        },
        "unit_limit": UNIT_LIMIT,
        "upgrade_income": {"cost": UPGRADE_INCOME_COST, "step": UPGRADE_INCOME_STEP, "cap": INCOME_CAP},
        "lane_length": LANE_LENGTH,
        "start_income": START_INCOME,
    }
