"""試合の状態(資金・収入・基地・ユニット・召喚クールタイム・乱数)、観測、行動の判定、状態の記録。

行動が実行できるかの判定はここだけが持つ(ボット側の can_execute は観測とカタログからの写し)。
乱数は random.Random(scenario.seed) の1本だけを持ち、召喚位置のずれと戦闘だけが使う。
step は1tick(収入 → クールタイム → 戦闘 → 撃破 → 移動)を進め、戦闘の記録をイベントと指標に変える。
状態ログは開始時(生成時)・state_interval の倍数の tick・終了時(close)に記録する。
"""
import random

from arena_interface import SCHEMA_VERSION
from arena_interface.validate import validate_action

from .combat import UnitState, resolve_tick
from .metrics import MetricsRecorder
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
        self.metrics = MetricsRecorder()
        self.snapshot()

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
                self.metrics.on_upgrade(player, UPGRADE_INCOME_COST)
                self.log("upgrade_income", cause={"action_seq": seq}, player=player, income=self.income[player])
        self.actions.append({"tick": self.tick, "player": player, "action": action, "valid": reason is None,
                             "reason": reason or "ok"})
        if reason:
            self.metrics.on_invalid(player, reason)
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
        self.metrics.on_spawn(player, kind, spec.cost)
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

    def step(self):
        """1tick 進める。state_interval の倍数の tick なら状態を記録する。"""
        for p, amount in enumerate(self.start_tick()):
            if amount:
                self.metrics.on_income(p, amount)
        for r in resolve_tick(self.units, self.base_hp, self.rng):
            self._record(r)
        if self.tick % self.sc.state_interval == 0:
            self.snapshot()

    def _record(self, r):
        """戦闘の記録の素を契約のイベントと指標に変換する。由来は攻撃者(撃破なら撃破者)の生成元の行動。"""
        a = r.attacker
        cause = {"action_seq": a.origin, "unit_id": a.id} if a is not None else None
        if r.kind == "hit":
            self.metrics.on_hit(a.owner, a.type, r.target.type, r.damage)
            self.log("hit", cause, player=a.owner, target_player=r.target_player, unit=a.type,
                     target=r.target.type, damage=r.damage, id=a.id, target_id=r.target.id)
        elif r.kind == "base_hit":
            self.metrics.on_hit(a.owner, a.type, None, r.damage)
            self.log("base_hit", cause, player=a.owner, target_player=r.target_player, damage=r.damage,
                     hp=r.base_hp_after, id=a.id)
        else:
            t = r.target
            extra = {}
            if a is not None:
                self.metrics.on_death(t.owner, t.type, a.owner, a.type)
                extra["killer_id"] = a.id
            self.log("death", cause, player=t.owner, unit=t.type, id=t.id, **extra)

    def finished(self):
        return self.tick >= self.sc.max_ticks or min(self.base_hp) <= 0

    def end_reason(self):
        """自然な終わり方(基地の破壊か最大tick)。"""
        return "base_destroyed" if min(self.base_hp) <= 0 else "max_ticks"

    def winner(self):
        """基地HPの多い陣営。同じ(両方0を含む)なら引き分けの None。"""
        b = self.base_hp
        return None if b[0] == b[1] else (0 if b[0] > b[1] else 1)

    def summary(self, end_reason):
        """契約の必須項目と追加指標。damage_dealt は基地とユニットへの与ダメージの和。"""
        n = len(self.actions)
        bad = sum(not a["valid"] for a in self.actions)
        extras = self.metrics.extras(end_reason)
        dealt = [extras["base_damage_dealt"][p] + extras["unit_damage_dealt"][p] for p in (0, 1)]
        return {"schema_version": SCHEMA_VERSION, "game": "battlecats", "winner": self.winner(),
                "ticks": self.tick, "seed": self.sc.seed, "base_hp": list(self.base_hp),
                "money": list(self.money), "action_count": n, "invalid_actions": bad,
                "invalid_action_rate": round(bad / n, 4) if n else 0.0, "damage_dealt": dealt, **extras}

    def close(self, end_reason, **extra):
        """終了時の状態の記録(最後の記録と tick が違うとき)・サマリー・match_end を記録し、サマリーを返す。
        extra は match_end に足す項目(stopped_by / aborted)。
        """
        if self.states[-1]["tick"] != self.tick:
            self.snapshot()
        summ = self.summary(end_reason)
        self.log("match_end", cause={"action_seq": None}, winner=summ["winner"], ticks=summ["ticks"],
                 base_hp=summ["base_hp"], end_reason=end_reason, **extra)
        return summ

    def snapshot(self):
        """状態の記録を1件足す(両陣営の資金・収入・基地HPと全ユニット、ID昇順)。"""
        self.states.append({"tick": self.tick, "money": list(self.money), "base_hp": list(self.base_hp),
                            "income": list(self.income),
                            "units": [{"id": u.id, "owner": u.owner, "type": u.type, "position": u.position,
                                       "hp": u.hp} for u in sorted(self.units, key=lambda u: u.id)]})
