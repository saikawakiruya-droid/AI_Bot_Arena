"""ダミーエージェント。方針(Policy)と故障注入(Faults)を組み合わせる。

Policy: observation -> action の関数オブジェクト。
Faults: 指定tickで例外(timeout/error)、無効な行動、形式の壊れた応答、遅延を注入する。
エンジン側のタイムアウト・エラー処理・無効行動の扱いを検証するためのもの。
"""
import random
import time
from dataclasses import dataclass, field

from arena_interface.validate import RULE_OPS, validate_rule_bot, assert_valid

WAIT = {"action": "wait"}


class FixedPolicy:
    def __init__(self, action):
        self.action = action

    def __call__(self, obs):
        return dict(self.action)


class ThresholdPolicy:
    """にゃんこ型: 資金に応じて召喚(資金不足の行動は出さない)。"""

    def __call__(self, obs):
        money, enemies = obs["money"], len(obs["enemy_units"])
        if enemies >= 2 and money >= 150:
            return {"action": "spawn", "unit": "archer"}
        if money >= 200 and obs["income"] < 30:
            return {"action": "upgrade_income"}
        if money >= 100:
            return {"action": "spawn", "unit": "shield"}
        if money >= 50:
            return {"action": "spawn", "unit": "swordsman"}
        return dict(WAIT)


class RandomPolicy:
    """形式上は常に有効な行動をランダムに返す(資金は考慮しない)。seed固定で再現可能。"""

    def __init__(self, game="battlecats", seed=0, width=20, height=12):
        self.game, self.rng, self.w, self.h = game, random.Random(seed), width, height

    def __call__(self, obs):
        r = self.rng
        if self.game == "battlecats":
            return r.choice([{"action": "spawn", "unit": r.choice(["swordsman", "shield", "archer"])},
                             {"action": "upgrade_income"}, dict(WAIT)])
        c = r.choice(["build", "upgrade", "train", "deploy", "wait"])
        if c == "build":
            return {"action": "build", "building": r.choice(["tower", "mine", "wall"]),
                    "x": r.randrange(self.w), "y": r.randrange(self.h)}
        if c == "upgrade":
            bs = obs["my_buildings"]
            return {"action": "upgrade", "building_id": r.choice(bs)["id"] if bs else 0}
        if c in ("train", "deploy"):
            a = {"action": c, "unit": r.choice(["soldier", "archer"])}
            if c == "deploy":
                a.update(x=r.randrange(self.w), y=r.randrange(self.h))
            return a
        return dict(WAIT)


class ClashScriptPolicy:
    """クラクラ型: 序盤に鉱山→塔、あとは訓練して敵側へ出撃する固定スクリプト。"""

    def __init__(self):
        self.step = 0

    def __call__(self, obs):
        self.step += 1
        w, p = obs["map"]["width"], obs["player"]
        mine_x = 2 if p == 0 else w - 3
        deploy_x = w // 2 - 1 if p == 0 else w // 2
        have = {b["type"] for b in obs["my_buildings"]}
        if "mine" not in have and obs["money"] >= 80:
            return {"action": "build", "building": "mine", "x": mine_x, "y": 1}
        if obs["trained"] > 0:
            return {"action": "deploy", "unit": "soldier", "x": deploy_x, "y": 5}
        if obs["money"] >= 30:
            return {"action": "train", "unit": "soldier"}
        return dict(WAIT)


class RuleBotPolicy:
    """arena-interface のルールボットJSONを実行する(契約の参照実装・最小版)。"""
    _OPS = {">=": lambda a, b: a >= b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b,
            "<": lambda a, b: a < b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b}

    def __init__(self, doc):
        assert_valid(validate_rule_bot(doc))
        assert set(RULE_OPS) == set(self._OPS)
        self.rules = doc["rules"]

    @staticmethod
    def _vars(obs):
        return {"money": obs["money"], "income": obs["income"], "tick": obs["tick"],
                "my_base_hp": obs["my_base_hp"], "enemy_base_hp": obs["enemy_base_hp"],
                "my_unit_count": len(obs["my_units"]), "enemy_count": len(obs["enemy_units"])}

    def __call__(self, obs):
        v = self._vars(obs)
        for r in self.rules:
            c = r["when"]
            if c == "always" or all(self._OPS[x["op"]](v[x["var"]], x["value"]) for x in c["all"]):
                return dict(r["do"])
        return dict(WAIT)


@dataclass
class Faults:
    timeout_ticks: set = field(default_factory=set)   # この tick は TimeoutError を送出
    error_ticks: set = field(default_factory=set)     # この tick は RuntimeError を送出
    invalid_ticks: set = field(default_factory=set)   # この tick は未知の行動を返す
    garbage_ticks: set = field(default_factory=set)   # この tick は行動でない値を返す
    latency_s: float = 0.0                            # 毎回の遅延(秒)


class AgentMock:
    """エンジンのボットIF(decide)に合わせたダミーエージェント。"""

    def __init__(self, policy, faults=None):
        self.policy, self.faults = policy, faults or Faults()
        self.calls = 0

    def decide(self, obs):
        self.calls += 1
        f, t = self.faults, obs["tick"]
        if f.latency_s:
            time.sleep(f.latency_s)
        if t in f.timeout_ticks:
            raise TimeoutError("mock agent timeout")
        if t in f.error_ticks:
            raise RuntimeError("mock agent error")
        if t in f.invalid_ticks:
            return {"action": "dragon_breath"}
        if t in f.garbage_ticks:
            return "not-an-action"
        return self.policy(obs)
