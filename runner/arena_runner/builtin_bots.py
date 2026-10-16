"""信頼できる組み込みボットの登録表(ゲームごとの基準ボット)。

組み込みボットは runner と同じプロセスで動く(1.2)。各ボットは固定の版の番号を持ち、
動作を変えたら版を上げる(相手の母集団の固定、6.3)。factory の引数は (試合のシード, 陣営) で、
乱数を使うボットはこれから乱数を作って決定的にする(11.1)。
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Any, Callable

from .errors import ConfigError
from .types import BotRef

Bot = Any                                  # decide(obs) -> dict を持つもの
BotFactoryFn = Callable[[int, int], Bot]   # (seed, seat) -> Bot

_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]+$")
WAIT = {"action": "wait"}


@dataclass(frozen=True)
class BuiltinEntry:
    version: int
    factory: BotFactoryFn


# ---- にゃんこ型 -------------------------------------------------------------

class IdleBot:
    """常に待機する。"""

    def __init__(self, seed: int = 0, seat: int = 0) -> None:
        pass

    def decide(self, obs: dict) -> dict:
        return dict(WAIT)


class RushBot:
    """資金があれば剣士を出す。"""

    def __init__(self, seed: int = 0, seat: int = 0) -> None:
        pass

    def decide(self, obs: dict) -> dict:
        if obs["money"] >= 50:
            return {"action": "spawn", "unit": "swordsman"}
        return dict(WAIT)


class EcoBot:
    """収入アップを上限まで優先し、その後は盾を出す。"""

    INCOME_CAP = 30

    def __init__(self, seed: int = 0, seat: int = 0) -> None:
        pass

    def decide(self, obs: dict) -> dict:
        if obs["income"] < self.INCOME_CAP:
            if obs["money"] >= 200:
                return {"action": "upgrade_income"}
            return dict(WAIT)
        if obs["money"] >= 100:
            return {"action": "spawn", "unit": "shield"}
        return dict(WAIT)


class RandomBot:
    """形式上正しい行動を乱数で選ぶ(資金は考えない)。乱数は (シード, 陣営) から作る。"""

    def __init__(self, seed: int = 0, seat: int = 0) -> None:
        self.rng = random.Random(f"builtin-random:{seed}:{seat}")

    def decide(self, obs: dict) -> dict:
        r = self.rng
        choice = r.choice(["spawn", "upgrade_income", "wait"])
        if choice == "spawn":
            return {"action": "spawn", "unit": r.choice(["swordsman", "shield", "archer"])}
        return {"action": choice}


# ---- クラクラ型 -------------------------------------------------------------

class TurtleBot:
    """自陣の町役場の前に塔を建て、建てる場所が尽きたら塔を強化する。"""

    def __init__(self, seed: int = 0, seat: int = 0) -> None:
        pass

    @staticmethod
    def _spots(obs: dict) -> list[tuple[int, int]]:
        w, h, p = obs["map"]["width"], obs["map"]["height"], obs["player"]
        half = w // 2
        town_x = 1 if p == 0 else w - 2
        direction = 1 if p == 0 else -1
        spots = []
        for dx in (2, 3, 4):
            for dy in (0, -2, 2, -4, 4):
                x, y = town_x + dx * direction, h // 2 + dy
                own = 0 <= x <= half - 1 if p == 0 else half <= x <= w - 1
                if own and 0 <= y < h:
                    spots.append((x, y))
        return spots

    def decide(self, obs: dict) -> dict:
        used = {(b["x"], b["y"]) for b in obs["my_buildings"]}
        free = [s for s in self._spots(obs) if s not in used]
        if free:
            if obs["money"] >= 100:
                x, y = free[0]
                return {"action": "build", "building": "tower", "x": x, "y": y}
            return dict(WAIT)
        for b in obs["my_buildings"]:
            if b["type"] == "tower" and b["level"] < 3 and obs["money"] >= 50 * b["level"]:
                return {"action": "upgrade", "building_id": b["id"]}
        return dict(WAIT)


class RaiderBot:
    """兵士を訓練し、訓練済みがいれば中央から出撃させる。"""

    def __init__(self, seed: int = 0, seat: int = 0) -> None:
        pass

    def decide(self, obs: dict) -> dict:
        w, h, p = obs["map"]["width"], obs["map"]["height"], obs["player"]
        if obs["trained"] > 0:
            x = w // 2 if p == 0 else w // 2 - 1
            return {"action": "deploy", "unit": "soldier", "x": x, "y": h // 2}
        if obs["money"] >= 30:
            return {"action": "train", "unit": "soldier"}
        return dict(WAIT)


def _classic(preset: str) -> BotFactoryFn:
    """本物のクラクラ型の既定ボット(game-clash/clash_bots)を作る factory。

    clash_engine・clash_bots は選ばれたとき(factory の呼び出し時)だけ読み込む。既定ボットは状態も乱数も
    持たず、盤面の大きさを観測から読むので、(シード, 陣営) によらず同じ作り方でどのシナリオでも決定的に動く。
    既定ボットの動作を変えたら、下の登録表の版を上げる。
    """
    def factory(seed: int, seat: int) -> Bot:
        import clash_bots
        import clash_engine
        return clash_bots.make_preset(preset, clash_engine.catalog("basic"))
    factory.__name__ = f"classic_{preset}"
    return factory


BUILTIN: dict[str, dict[str, BuiltinEntry]] = {
    "battlecats": {
        "idle": BuiltinEntry(1, IdleBot),
        "rush": BuiltinEntry(1, RushBot),
        "eco": BuiltinEntry(1, EcoBot),
        "random": BuiltinEntry(1, RandomBot),
    },
    "clash": {
        "idle": BuiltinEntry(1, IdleBot),
        "turtle": BuiltinEntry(1, TurtleBot),
        "raider": BuiltinEntry(1, RaiderBot),
        # 本物のクラクラ型の既定ボット(本物のエンジン向け。runner/config.json で clash に clash_engine を割り当てて使う)
        "classic_rush": BuiltinEntry(1, _classic("rush")),
        "classic_turtle": BuiltinEntry(1, _classic("turtle")),
        "classic_eco": BuiltinEntry(1, _classic("eco")),
        "classic_balanced": BuiltinEntry(1, _classic("balanced")),
        "classic_rule": BuiltinEntry(1, _classic("rule_sample")),
    },
}


def _game_table(game: str) -> dict[str, BuiltinEntry]:
    if game not in BUILTIN:
        raise ConfigError(f"ゲーム {game!r} の組み込みボットはありません。",
                          f"選べるゲーム: {', '.join(sorted(BUILTIN))}")
    return BUILTIN[game]


def builtin_names(game: str) -> list[str]:
    return sorted(_game_table(game))


def get_builtin(game: str, name: str, version: int | None = None) -> BuiltinEntry:
    """登録表の項目を返す。未登録の名前・版は選べる名前つきの ConfigError(1.6)。"""
    table = _game_table(game)
    if name not in table:
        raise ConfigError(f"ゲーム {game} の組み込みボット {name!r} は登録されていません。",
                          f"選べる組み込みボット: {', '.join(sorted(table))}")
    entry = table[name]
    if version is not None and version != entry.version:
        choices = ", ".join(f"builtin:{n}@{e.version}" for n, e in sorted(table.items()))
        raise ConfigError(f"組み込みボット builtin:{name}@{version} はありません(登録されている版は {entry.version})。",
                          f"選べる組み込みボット: {choices}")
    return entry


def register_builtin(game: str, name: str, version: int, factory: BotFactoryFn) -> BotRef:
    """呼び出し側のコードとして信頼されるボットを実行時に登録する。既にある名前は上書きしない。"""
    table = _game_table(game)
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(f"組み込みボットの名前 {name!r} が正しくありません。",
                          "英数字・_・- だけの名前にしてください。")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ConfigError(f"組み込みボット {name} の版 {version!r} が1以上の整数ではありません。",
                          "版には1以上の整数を指定してください。")
    if not callable(factory):
        raise ConfigError(f"組み込みボット {name} の factory が呼び出せません。",
                          "(シード, 陣営) を受け取りボットを返す関数を渡してください。")
    if name in table:
        raise ConfigError(f"ゲーム {game} の組み込みボット {name} は既に登録されています(版 {table[name].version})。",
                          "別の名前で登録してください。")
    table[name] = BuiltinEntry(version, factory)
    return BotRef("builtin", name, version)
