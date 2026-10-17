"""local-llm-agent のテスト共通部品。各テストは最初に `import helpers` する。

- 読み込みパスの設定: LLM エージェント(agent-loop/llm)・契約・本物のエンジン2種・runner・live-arena のフォルダを sys.path に足す。
- 小さな観測: battlecats_obs() / clash_obs()(契約の検証を通る。毎回新しい辞書)。
- カタログ: battlecats_catalog() / clash_catalog() / catalog_for(game)(本物のエンジンの short シナリオの値)。
"""
import copy
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
LLM_DIR = ROOT / "agent-loop" / "llm"
LIVE_DIR = ROOT / "live-arena"
NODE_DIRS = ("arena-interface", "game-battlecats", "game-clash", "runner")

for _p in (LLM_DIR, LIVE_DIR, *(ROOT / d for d in NODE_DIRS)):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_BATTLECATS_OBS = {
    "game": "battlecats",
    "tick": 3,
    "player": 0,
    "money": 100,
    "income": 10,
    "my_base_hp": 1000,
    "enemy_base_hp": 1000,
    "my_units": [{"id": 1, "type": "swordsman", "position": 11, "hp": 90}],
    "enemy_units": [{"id": 2, "type": "archer", "position": 87, "hp": 65}],
    "available_actions": ["spawn", "upgrade_income", "wait"],
}

_CLASH_OBS = {
    "game": "clash",
    "tick": 0,
    "player": 0,
    "money": 100,
    "income": 5,
    "my_base_hp": 300,
    "enemy_base_hp": 300,
    "my_units": [],
    "enemy_units": [],
    "available_actions": ["build", "upgrade", "train", "deploy", "wait"],
    "map": {"width": 20, "height": 12},
    "my_buildings": [
        {"id": 1, "type": "town_hall", "x": 1, "y": 6, "hp": 300, "level": 1},
        {"id": 3, "type": "tower", "x": 3, "y": 6, "hp": 150, "level": 1},
    ],
    "enemy_buildings": [{"id": 2, "type": "town_hall", "x": 18, "y": 6, "hp": 300, "level": 1}],
    "trained": 0,
}


def battlecats_obs(**overrides):
    """にゃんこ型の小さな観測(契約に適合)。overrides で項目を差し替える。"""
    obs = copy.deepcopy(_BATTLECATS_OBS)
    obs.update(overrides)
    return obs


def clash_obs(**overrides):
    """クラクラ型の小さな観測(契約に適合)。overrides で項目を差し替える。"""
    obs = copy.deepcopy(_CLASH_OBS)
    obs.update(overrides)
    return obs


def obs_for(game, **overrides):
    return battlecats_obs(**overrides) if game == "battlecats" else clash_obs(**overrides)


def battlecats_catalog(scenario="short"):
    import battlecats_engine
    return battlecats_engine.catalog(scenario)


def clash_catalog(scenario="short"):
    import clash_engine
    return clash_engine.catalog(scenario)


def catalog_for(game, scenario="short"):
    return battlecats_catalog(scenario) if game == "battlecats" else clash_catalog(scenario)
