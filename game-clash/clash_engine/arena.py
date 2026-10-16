"""試合の状態、観測、行動の判定(要件 3.1〜3.5, 3.7, 4.1, 4.3〜4.7, 9.1, 9.3, 10.1, 10.2, 10.5、設計 Arena)。

行動が実行できるかの判定はここだけが持つ(ボット側の can_execute は観測とカタログからの写し)。
乱数は random.Random(scenario.seed) の1本だけを持ち、戦闘だけが使う。
tick の進行・状態ログ・勝敗・サマリーは後のタスク(2.7)で足す。

行動の判定順(最初に当てはまった理由で無効):
  共通: 契約の形式 → 形式の誤りはモックと同じ規則(行動が辞書でなければ待機として記録)
  build: 範囲 → 使用中(建物・地形)→ 建物数の上限 → 資金
  upgrade: 自分の建物に無い ID → 最大レベル → 資金
  train: 兵舎なし → ユニット数の上限 → 資金
  deploy: その種類の訓練済みなし → 範囲 → 使用中(建物・地形)
"""
import random

from arena_interface.validate import validate_action

from . import economy, grid, rules
from .economy import TrainingQueue
from .metrics import DestructionLedger, MetricsRecorder
from .state import BuildingState, UnitState

ACTIONS = ("build", "upgrade", "train", "deploy", "wait")


def malformed_reason(action):
    """形式の誤りの理由(モックと同じ規則)。"""
    name = action.get("action") if isinstance(action, dict) else None
    if name not in ACTIONS:
        return "unknown_action"
    if name == "build" and action.get("building") not in rules.BUILDABLE:
        return "unknown_building"
    if name in ("train", "deploy") and action.get("unit") not in rules.UNITS:
        return "unknown_unit"
    return "bad_params"


class Arena:
    def __init__(self, scenario, provenance=False):
        self.sc = rules.resolve_scenario(scenario)
        self.provenance = provenance  # 真のときだけイベントに由来(cause)を付ける
        self.rng = random.Random(self.sc.seed)
        self.tick = 0
        self.money = [self.sc.start_money] * 2
        self.units = []                # UnitState、ID 昇順
        self.buildings = []            # BuildingState、ID 昇順
        self.trained = [dict.fromkeys(rules.UNITS, 0) for _ in (0, 1)]
        self.queues = [TrainingQueue(), TrainingQueue()]
        self.map_version = 0
        self.obstacles = grid.all_obstacles(self.sc)
        self.next_id = 1
        self.events, self.states, self.actions = [], [], []
        self.metrics = MetricsRecorder()
        self.ledger = DestructionLedger()
        for p in (0, 1):
            x, y = grid.town_hall_position(self.sc, p)
            b = self._add_building(p, "town_hall", x, y, None)
            self.ledger.on_built(p, b.type, b.hp)

    @property
    def scenario(self):
        return self.sc

    # --- 補助 ---

    def _add_building(self, owner, kind, x, y, origin):
        b = BuildingState(id=self.next_id, owner=owner, type=kind, x=x, y=y,
                          hp=rules.BUILDINGS[kind].levels[0].hp, origin=origin)
        self.next_id += 1
        self.buildings.append(b)
        return b

    def buildings_of(self, player):
        return [b for b in self.buildings if b.owner == player]

    def town_hall(self, player):
        return next(b for b in self.buildings if b.owner == player and b.type == "town_hall")

    def _occupied(self, cell):
        return cell in self.obstacles or any((b.x, b.y) == cell for b in self.buildings)

    def log(self, kind, cause=None, **fields):
        """cause はイベントの由来 {"action_seq": int | None, "unit_id"?, "building_id"?}。provenance のときだけ付ける。"""
        ev = {"tick": self.tick, "event": kind, **fields}
        if self.provenance:
            ev["cause"] = cause if cause is not None else {"action_seq": None}
        self.events.append(ev)

    # --- 観測 ---

    def observe(self, player):
        """契約の観測。毎回新しい辞書を返す(後の状態の変化に影響されない)。"""
        def pub_u(u):
            return {"id": u.id, "type": u.type, "x": u.x, "y": u.y, "hp": u.hp}

        def pub_b(b):
            return {"id": b.id, "type": b.type, "x": b.x, "y": b.y, "hp": b.hp, "level": b.level}

        units = sorted(self.units, key=lambda u: u.id)
        blds = sorted(self.buildings, key=lambda b: b.id)
        trained = dict(self.trained[player])
        return {"game": "clash", "tick": self.tick, "player": player, "money": self.money[player],
                "income": economy.income_of(self.buildings_of(player)),
                "my_base_hp": self.town_hall(player).hp, "enemy_base_hp": self.town_hall(1 - player).hp,
                "my_units": [pub_u(u) for u in units if u.owner == player],
                "enemy_units": [pub_u(u) for u in units if u.owner != player],
                "available_actions": list(ACTIONS),
                "map": {"width": self.sc.width, "height": self.sc.height,
                        "obstacles": [[x, y] for x, y in sorted(self.obstacles)]},
                "my_buildings": [pub_b(b) for b in blds if b.owner == player],
                "enemy_buildings": [pub_b(b) for b in blds if b.owner != player],
                "trained": sum(trained.values()),
                "trained_units": trained,
                "training": [{"unit": e.unit, "remaining": e.remaining} for e in self.queues[player].entries]}

    # --- 行動 ---

    def act(self, player, action):
        """行動を判定して適用し、actions とイベントに記録する。"""
        seq = len(self.actions)  # この行動が actions に入る添字(行動番号)
        if validate_action(action, "clash"):
            reason = malformed_reason(action)
            if not isinstance(action, dict):
                action = {"action": "wait"}
        else:
            handler = getattr(self, "_" + action["action"])
            reason = handler(player, action, seq)
        self.actions.append({"tick": self.tick, "player": player, "action": action, "valid": reason is None,
                             "reason": reason or "ok"})
        if reason:
            self.metrics.on_invalid(player, reason)
            self.log("invalid_action", {"action_seq": seq}, player=player, reason=reason)

    def _wait(self, player, action, seq):
        return None

    def _build(self, player, action, seq):
        kind, cell = action["building"], (action["x"], action["y"])
        cost = rules.BUILDINGS[kind].cost
        th_level = self.town_hall(player).level
        if not grid.in_build_zone(self.sc, player, cell):
            return "out_of_bounds"
        if self._occupied(cell):
            return "occupied"
        if sum(b.type == kind for b in self.buildings_of(player)) >= economy.building_limit_of(th_level, kind):
            return "building_limit"
        if self.money[player] < cost:
            return "insufficient_money"
        self.money[player] -= cost
        b = self._add_building(player, kind, cell[0], cell[1], seq)
        self.metrics.on_spend(player, cost)
        self.ledger.on_built(player, kind, b.hp)
        self.map_version += 1
        self.log("build", {"action_seq": seq, "building_id": b.id},
                 player=player, building=kind, id=b.id, x=b.x, y=b.y, level=b.level)
        return None

    def _upgrade(self, player, action, seq):
        b = next((b for b in self.buildings_of(player) if b.id == action["building_id"]), None)
        if b is None:
            return "not_found"
        if b.level >= rules.MAX_LEVEL:
            return "max_level"
        levels = rules.BUILDINGS[b.type].levels
        cost = levels[b.level - 1].upgrade_cost
        if self.money[player] < cost:
            return "insufficient_money"
        self.money[player] -= cost
        old_max, new_max = levels[b.level - 1].hp, levels[b.level].hp
        b.level += 1
        b.hp = new_max - (old_max - b.hp)   # 失った分は戻らない
        self.metrics.on_spend(player, cost)
        self.ledger.on_upgraded(player, b.type, new_max - old_max)
        self.map_version += 1
        self.log("upgrade", {"action_seq": seq, "building_id": b.id},
                 player=player, id=b.id, level=b.level, building=b.type)
        return None

    def _train(self, player, action, seq):
        kind = action["unit"]
        spec = rules.UNITS[kind]
        if not any(b.type == "barracks" and b.hp > 0 for b in self.buildings_of(player)):
            return "no_barracks"
        army = (sum(u.owner == player for u in self.units) + sum(self.trained[player].values())
                + len(self.queues[player]))
        if army >= economy.army_cap_of(self.town_hall(player).level):
            return "unit_limit"
        if self.money[player] < spec.train_cost:
            return "insufficient_money"
        self.money[player] -= spec.train_cost
        self.queues[player].push(kind, seq)
        self.metrics.on_spend(player, spec.train_cost)
        self.log("train", {"action_seq": seq}, player=player, unit=kind, remaining=spec.train_time)
        return None

    def _deploy(self, player, action, seq):
        kind, cell = action["unit"], (action["x"], action["y"])
        if self.trained[player][kind] <= 0:
            return "no_trained_unit"
        if not grid.in_deploy_zone(self.sc, player, cell):
            return "out_of_bounds"
        if self._occupied(cell):
            return "occupied"
        self.trained[player][kind] -= 1
        u = UnitState(id=self.next_id, owner=player, type=kind, x=cell[0], y=cell[1], hp=rules.UNITS[kind].hp,
                      origin=seq)
        self.next_id += 1
        self.units.append(u)
        self.metrics.on_deploy(player, kind)
        self.log("deploy", {"action_seq": seq, "unit_id": u.id}, player=player, unit=kind, id=u.id, x=u.x, y=u.y)
        return None
