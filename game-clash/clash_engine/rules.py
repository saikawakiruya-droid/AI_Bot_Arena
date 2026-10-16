"""ルールの値の唯一の出どころ(ユニット・建物・タウンホールのレベル・経済・乱数・経路の係数・シナリオ)と catalog()。

行動の判定・戦闘・カタログはすべてここの定数を参照する(値を重複して定義しない)。
バランスの調整はこのファイルの値と既定ボットの閾値の変更だけで行う。

建物の種類(兵舎を含む)は、契約の語彙(0.3)に依存させずここで持つ。
"""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class UnitSpec:
    train_cost: int
    train_time: int
    hp: int
    attack: int
    range: int
    attack_interval: int
    move_every: int
    prefers: str | None              # 優先する建物の種類(無ければ最も近い建物)


@dataclass(frozen=True)
class BuildingLevel:
    hp: int
    upgrade_cost: int | None         # 次のレベルへの費用(最大レベルは None)
    attack: int = 0
    income: int = 0
    slots: int = 0                   # 訓練の並行数


@dataclass(frozen=True)
class BuildingSpec:
    cost: int | None                 # town_hall は None(建てない)
    levels: tuple[BuildingLevel, ...]
    range: int = 0                   # tower のみ
    attack_interval: int = 0         # tower のみ


@dataclass(frozen=True)
class TownHallLevel:
    money_cap: int                   # 収入で到達できる資金の上限
    army_cap: int                    # 出撃中 + 訓練済み + 訓練中
    limits: MappingProxyType         # 建物数の上限(キーは BUILDABLE)


MAX_LEVEL = 3

# キーは契約の UNITS["clash"] と同じ2種(射程・距離はマンハッタン距離、移動は4方向)
UNITS = {
    "soldier": UnitSpec(train_cost=30, train_time=4, hp=90, attack=10, range=1,
                        attack_interval=2, move_every=2, prefers="tower"),
    "archer": UnitSpec(train_cost=50, train_time=6, hp=45, attack=9, range=3,
                       attack_interval=2, move_every=2, prefers=None),
}

# 建物の種類(契約 0.3 の BUILDINGS と同じ並び)と建てられる種類
BUILDINGS = {
    "town_hall": BuildingSpec(cost=None, levels=(
        BuildingLevel(hp=600, upgrade_cost=250),
        BuildingLevel(hp=800, upgrade_cost=500),
        BuildingLevel(hp=1000, upgrade_cost=None),
    )),
    "tower": BuildingSpec(cost=100, range=4, attack_interval=2, levels=(
        BuildingLevel(hp=220, upgrade_cost=80, attack=12),
        BuildingLevel(hp=280, upgrade_cost=160, attack=15),
        BuildingLevel(hp=340, upgrade_cost=None, attack=18),
    )),
    "mine": BuildingSpec(cost=80, levels=(
        BuildingLevel(hp=120, upgrade_cost=60, income=4),
        BuildingLevel(hp=150, upgrade_cost=120, income=6),
        BuildingLevel(hp=180, upgrade_cost=None, income=8),
    )),
    "wall": BuildingSpec(cost=15, levels=(
        BuildingLevel(hp=150, upgrade_cost=15),
        BuildingLevel(hp=250, upgrade_cost=30),
        BuildingLevel(hp=400, upgrade_cost=None),
    )),
    "barracks": BuildingSpec(cost=120, levels=(
        BuildingLevel(hp=200, upgrade_cost=100, slots=1),
        BuildingLevel(hp=250, upgrade_cost=200, slots=2),
        BuildingLevel(hp=300, upgrade_cost=None, slots=3),
    )),
}
BUILDABLE = ("tower", "mine", "wall", "barracks")


def _limits(tower, mine, wall, barracks):
    return MappingProxyType({"tower": tower, "mine": mine, "wall": wall, "barracks": barracks})


TOWN_HALL_LEVELS = (
    TownHallLevel(money_cap=800, army_cap=10, limits=_limits(2, 2, 12, 1)),
    TownHallLevel(money_cap=1200, army_cap=16, limits=_limits(3, 3, 20, 2)),
    TownHallLevel(money_cap=1600, army_cap=22, limits=_limits(4, 4, 28, 2)),
)

# 経済: 観測の income は1回に加わる額(基本 + 鉱山の合計)
START_INCOME = 6
INCOME_EVERY = 5

# 乱数: ダメージ = attack + 一様整数[-floor(attack*DAMAGE_SPREAD), +floor(attack*DAMAGE_SPREAD)](最小1)
DAMAGE_SPREAD = 0.2

# 経路: 敵の建物のマスの通過の長さ = 1 + ceil(そのレベルの最大HP / BREAK_HP_PER_STEP)
BREAK_HP_PER_STEP = 25

# 建設範囲の幅 = floor(W * 分子 / 分母)(自陣側の端から)
BUILD_DEPTH_RATIO = (2, 5)


@dataclass
class Scenario:
    """モックと同じ項目名 + obstacles(dataclasses.replace で複製できる)。幅は偶数に限る。"""
    name: str
    seed: int = 1
    width: int = 20
    height: int = 12
    max_ticks: int = 600
    interval: int = 5
    state_interval: int = 10
    start_money: int = 300
    obstacles: tuple[tuple[int, int], ...] = ()   # 先手側の地形。後手側は左右反転して足す


SCENARIOS = {
    "basic": Scenario("basic", seed=1, width=20, height=12, max_ticks=600,
                      obstacles=((8, 2), (8, 3), (8, 8), (8, 9))),
    "short": Scenario("short", seed=2, width=20, height=12, max_ticks=20),
    "wide": Scenario("wide", seed=3, width=30, height=16, max_ticks=800,
                     obstacles=((12, 3), (12, 4), (12, 11), (12, 12), (14, 7))),
}


def resolve_scenario(scenario):
    """シナリオ名または Scenario を Scenario にする。無い名前は選べる名前つきの ValueError。"""
    if isinstance(scenario, Scenario):
        return scenario
    try:
        return SCENARIOS[scenario]
    except (KeyError, TypeError):
        raise ValueError(f"シナリオ {scenario!r} はありません。選べるシナリオ: {', '.join(SCENARIOS)}") from None


def _build_x_range(width, player):
    """建設範囲 [x0, x1](両端を含む)。自陣側の端から幅 floor(W*2/5)。"""
    n, d = BUILD_DEPTH_RATIO
    depth = width * n // d
    return [0, depth - 1] if player == 0 else [width - depth, width - 1]


def _deploy_x_range(width, player):
    """出撃範囲 [x0, x1](両端を含む)。自陣側の半分。"""
    half = width // 2
    return [0, half - 1] if player == 0 else [half, width - 1]


def _town_hall_position(sc, player):
    return [1, sc.height // 2] if player == 0 else [sc.width - 2, sc.height // 2]


def _level_dict(lv):
    return {"hp": lv.hp, "upgrade_cost": lv.upgrade_cost, "attack": lv.attack, "income": lv.income, "slots": lv.slots}


def catalog(scenario="basic"):
    """ルールの値の公開窓口。値はすべて行動の判定・戦闘と同じ定数から作る。毎回新しい辞書を返す。"""
    sc = resolve_scenario(scenario)
    tower = BUILDINGS["tower"]
    town_hall = BUILDINGS["town_hall"]
    return {
        # モックと同じ名前・意味の項目
        "game": "clash",
        "money_cap": TOWN_HALL_LEVELS[0].money_cap,
        "income_every": INCOME_EVERY,
        "max_ticks": sc.max_ticks,
        "interval": sc.interval,
        "units": {
            name: {
                "hp": u.hp,
                "damage": u.attack,
                "range": u.range,
                "train_cost": u.train_cost,
                "attack": u.attack,
                "train_time": u.train_time,
                "attack_interval": u.attack_interval,
                "move_every": u.move_every,
                "prefers": u.prefers,
            }
            for name, u in UNITS.items()
        },
        "buildings": {
            name: {
                "hp": BUILDINGS[name].levels[0].hp,
                "cost": BUILDINGS[name].cost,
                "levels": [_level_dict(lv) for lv in BUILDINGS[name].levels],
            }
            for name in BUILDABLE
        },
        "town_hall_hp": town_hall.levels[0].hp,
        "upgrade": {"max_level": MAX_LEVEL},
        "mine_income": BUILDINGS["mine"].levels[0].income,
        "tower": {"damage": tower.levels[0].attack, "range": tower.range, "every": tower.attack_interval},
        "map": {"width": sc.width, "height": sc.height},
        "build_x_range": [_build_x_range(sc.width, p) for p in (0, 1)],
        # 本物だけの項目
        "state_interval": sc.state_interval,
        "start_money": sc.start_money,
        "start_income": START_INCOME,
        "town_hall": {
            "levels": [
                {"hp": town_hall.levels[i].hp, "upgrade_cost": town_hall.levels[i].upgrade_cost,
                 "money_cap": th.money_cap, "army_cap": th.army_cap, "limits": dict(th.limits)}
                for i, th in enumerate(TOWN_HALL_LEVELS)
            ],
        },
        "deploy_x_range": [_deploy_x_range(sc.width, p) for p in (0, 1)],
        "obstacles": [[x, y] for x, y in sc.obstacles] + [[sc.width - 1 - x, y] for x, y in sc.obstacles],
        "town_hall_positions": [_town_hall_position(sc, p) for p in (0, 1)],
        "damage_spread": DAMAGE_SPREAD,
        "break_hp_per_step": BREAK_HP_PER_STEP,
    }
