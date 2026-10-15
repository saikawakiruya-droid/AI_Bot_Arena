"""試合の状態(資金・収入・基地・ユニット・召喚クールタイム・乱数)、観測、行動の判定、状態の記録。

行動が実行できるかの判定はここだけが持つ(ボット側の can_execute は観測とカタログからの写し)。
乱数は random.Random(scenario.seed) の1本だけを持ち、召喚位置のずれと戦闘だけが使う。
tick の残りの処理(戦闘の記録のイベント化・勝敗・サマリー)は Arena.step として後で足す。
"""
import random

from arena_interface.validate import validate_action

from .combat import UnitState
from .rules import (INCOME_CAP, INCOME_EVERY, LANE_LENGTH, MONEY_CAP, SPAWN_JITTER, SPAWN_OFFSET,
                    START_INCOME, UNIT_LIMIT, UNITS, UPGRADE_INCOME_COST, UPGRADE_INCOME_STEP)

ACTIONS = ("spawn", "upgrade_income", "wait")


def _malformed_reason(action):
    """形式の誤りの理由(モックと同じ規則)。"""
    name = action.get("action") if isinstance(action, dict) else None
    if name not in ACTIONS:
        return "unknown_action"
    return "unknown_unit" if name == "spawn" else "bad_params"


class Arena:
    def __init__(self, scenario, provenance=False):
        self.sc = scenario
        self.provenance = provenance  # 真のときだけイベントに由来(cause)を付ける
        self.rng = random.Random(scenario.seed)
        self.tick = 0
        self.money = [scenario.start_money] * 2
        self.income = [START_INCOME] * 2
        self.base_hp = [scenario.base_hp] * 2
        self.units = []  # UnitState、ID昇順
        self.spawn_cooldowns = [{k: 0 for k in UNITS} for _ in (0, 1)]
        self.next_id = 1
        self.events, self.states, self.actions = [], [], []

    def log(self, kind, cause=None, **fields):
        """cause はイベントの由来 {"action_seq": int | None, "unit_id"?: int}。provenance のときだけ付ける。"""
        ev = {"tick": self.tick, "event": kind, **fields}
        if self.provenance:
            ev["cause"] = cause if cause is not None else {"action_seq": None}
        self.events.append(ev)

    @staticmethod
    def _pub(u):
        return {"id": u.id, "type": u.type, "position": u.position, "hp": u.hp}

    def observe(self, player):
        """契約の観測。毎回新しい辞書を返す(後の状態の変化に影響されない)。"""
        units = sorted(self.units, key=lambda u: u.id)
        return {"game": "battlecats", "tick": self.tick, "player": player, "money": self.money[player],
                "income": self.income[player], "my_base_hp": self.base_hp[player],
                "enemy_base_hp": self.base_hp[1 - player],
                "my_units": [self._pub(u) for u in units if u.owner == player],
                "enemy_units": [self._pub(u) for u in units if u.owner != player],
                "available_actions": list(ACTIONS),
                "spawn_cooldowns": dict(self.spawn_cooldowns[player])}

    def act(self, player, action):
        """行動を判定して適用し、actions とイベントに記録する。
        判定順: 契約の形式 → 召喚: 資金 → ユニット数の上限 → クールタイム / 収入アップ: 資金 → 収入の上限。
        """
        seq = len(self.actions)  # この行動が actions に入る添字(行動番号)
        reason, extra = None, {}
        if validate_action(action, "battlecats"):
            reason = _malformed_reason(action)
            if not isinstance(action, dict):
                action = {"action": "wait"}
        elif action["action"] == "spawn":
            kind = action["unit"]
            spec = UNITS[kind]
            remaining = self.spawn_cooldowns[player][kind]
            if self.money[player] < spec.cost:
                reason = "insufficient_money"
            elif sum(u.owner == player for u in self.units) >= UNIT_LIMIT:
                reason = "unit_limit"
            elif remaining > 0:
                reason, extra = "spawn_cooldown", {"remaining": remaining}
            else:
                self._spawn(player, kind, seq)
        elif action["action"] == "upgrade_income":
            if self.money[player] < UPGRADE_INCOME_COST:
                reason = "insufficient_money"
            elif self.income[player] >= INCOME_CAP:
                reason = "income_cap"
            else:
                self.money[player] -= UPGRADE_INCOME_COST
                self.income[player] += UPGRADE_INCOME_STEP
                self.log("upgrade_income", cause={"action_seq": seq}, player=player, income=self.income[player])
        self.actions.append({"tick": self.tick, "player": player, "action": action, "valid": reason is None,
                             "reason": reason or "ok"})
        if reason:
            self.log("invalid_action", cause={"action_seq": seq}, player=player, reason=reason, **extra)

    def _spawn(self, player, kind, seq):
        spec = UNITS[kind]
        self.money[player] -= spec.cost
        jitter = self.rng.randint(0, SPAWN_JITTER)
        pos = SPAWN_OFFSET + jitter if player == 0 else LANE_LENGTH - SPAWN_OFFSET - jitter
        uid = self.next_id
        self.next_id += 1
        self.units.append(UnitState(id=uid, owner=player, type=kind, position=pos, hp=spec.hp, origin=seq))
        self.spawn_cooldowns[player][kind] = spec.spawn_cooldown
        self.log("spawn", cause={"action_seq": seq, "unit_id": uid}, player=player, unit=kind, id=uid,
                 position=pos)

    def start_tick(self):
        """tick を1進め、収入の加算(INCOME_EVERY ごと、資金の上限まで)と召喚・攻撃のクールタイムの減少を行う。
        資金が上限以上のときは収入で変えない。実際に増えた額を陣営ごとに返す。
        """
        self.tick += 1
        gained = [0, 0]
        if self.tick % INCOME_EVERY == 0:
            for p in (0, 1):
                if self.money[p] < MONEY_CAP:
                    new = min(MONEY_CAP, self.money[p] + self.income[p])
                    gained[p] = new - self.money[p]
                    self.money[p] = new
        for cds in self.spawn_cooldowns:
            for k in cds:
                cds[k] = max(0, cds[k] - 1)
        for u in self.units:
            u.attack_wait = max(0, u.attack_wait - 1)
        return gained

    def snapshot(self):
        """状態の記録を1件足す(両陣営の資金・収入・基地HPと全ユニット、ID昇順)。"""
        self.states.append({"tick": self.tick, "money": list(self.money), "base_hp": list(self.base_hp),
                            "income": list(self.income),
                            "units": [{"id": u.id, "owner": u.owner, "type": u.type, "position": u.position,
                                       "hp": u.hp} for u in sorted(self.units, key=lambda u: u.id)]})
