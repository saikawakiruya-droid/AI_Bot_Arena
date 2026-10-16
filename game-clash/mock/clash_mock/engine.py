"""2次元グリッドの簡易ダミーエンジン(契約の2次元拡張を早期に検証するためのもの)。

モックの簡略化(本物のエンジンとの差):
- 経路探索なし。ユニットは最寄りの敵建物へ「x方向→y方向」に直進する(壁・障害物は無視)
- 戦闘は建物とユニットの間のみ。ユニット同士は戦わない
- 勝敗: 敵のタウンホール破壊で勝ち。時間切れは敵建物の破壊率で判定
- 乱数は未使用(完全に決定論的)
"""
from dataclasses import dataclass, field

from arena_interface import SCHEMA_VERSION
from arena_interface.replay import build_replay
from arena_interface.validate import validate_action

#                  hp, cost
BUILD = {"tower": (150, 100), "mine": (100, 80), "wall": (60, 20)}
TOWN_HP = 300
#              hp, dmg, range, train_cost
UNIT = {"soldier": (40, 4, 1, 30), "archer": (25, 3, 3, 60)}
TOWER_DMG, TOWER_RANGE, TOWER_EVERY = 8, 3, 2
MAX_LEVEL = 3
UPGRADE_COST_PER_LEVEL = 50  # 強化のコストは「現在のレベル × これ」
UPGRADE_HP_GAIN = 20         # 強化1回で増える建物のHP
MINE_INCOME = 5              # 鉱山1つで増える収入
MONEY_CAP = 1000             # 収入の加算で切り詰める資金の上限(本 spec では挙動を変えない)
INCOME_EVERY = 5             # 収入を加算する間隔(tick)


def build_x_range(width, player):
    """陣営が建設できる x の範囲 [x0, x1](両端を含む)。先手は左半分、後手は右半分。"""
    half = width // 2
    return [0, half - 1] if player == 0 else [half, width - 1]


def upgrade_cost(level):
    """現在のレベルが level の建物を強化するコスト。"""
    return UPGRADE_COST_PER_LEVEL * level


@dataclass
class Scenario:
    name: str
    seed: int = 1
    width: int = 20
    height: int = 12
    max_ticks: int = 300
    interval: int = 5
    state_interval: int = 10
    start_money: int = 200


SCENARIOS = {
    "basic": Scenario("basic", max_ticks=300),
    "short": Scenario("short", seed=2, max_ticks=20),
    "wide": Scenario("wide", seed=3, width=30, height=16, max_ticks=300),
}


@dataclass
class MatchResult:
    scenario: Scenario
    events: list
    states: list
    summary: dict
    actions: list = field(default_factory=list)
    stopped_by: int | None = None  # 中断(投了)を求めた陣営。通常終了は None

    def replay(self):
        s = self.scenario
        return build_replay("clash", s.seed, self.events, self.states, self.summary,
                            {"scenario": s.name, "map": {"width": s.width, "height": s.height}})


class ClashArena:
    """provenance が真のとき、各イベントに由来 cause = {"action_seq", "unit_id"?, "building_id"?} を付ける。
    ユニット・建物は生成元の行動の添字を内部の "origin" に持つ(状態・観測には書き出さない)。"""
    def __init__(self, sc, provenance=False):
        self.sc, self.tick = sc, 0
        self.provenance = provenance
        self.money, self.income = [sc.start_money] * 2, [5, 5]
        self.trained = [0, 0]
        self.next_id = 1
        self.buildings, self.units = [], []
        self.events, self.states, self.actions = [], [], []
        self.damage_dealt = [0, 0]
        self.total_hp = [0, 0]
        for p, x in ((0, 1), (1, sc.width - 2)):
            self._add_building(p, "town_hall", x, sc.height // 2, TOWN_HP)
            self.total_hp[p] = TOWN_HP

    def _add_building(self, owner, kind, x, y, hp, origin=None):
        b = {"id": self.next_id, "owner": owner, "type": kind, "x": x, "y": y, "hp": hp, "level": 1,
             "origin": origin}
        self.next_id += 1
        self.buildings.append(b)
        return b

    def log(self, kind, cause=None, **kw):
        """cause は由来(None は「行動に由来しない」)。provenance のときだけイベントに付ける。"""
        ev = {"tick": self.tick, "event": kind, **kw}
        if self.provenance:
            ev["cause"] = cause if cause is not None else {"action_seq": None}
        self.events.append(ev)

    def _own_half(self, p, x):
        x0, x1 = build_x_range(self.sc.width, p)
        return x0 <= x <= x1

    def observe(self, p):
        pub = lambda b: {k: b[k] for k in ("id", "type", "x", "y", "hp", "level")}  # noqa: E731
        up = lambda u: {k: u[k] for k in ("id", "type", "x", "y", "hp")}  # noqa: E731
        th = lambda q: next((b["hp"] for b in self.buildings if b["owner"] == q and b["type"] == "town_hall"), 0)  # noqa: E731
        return {"game": "clash", "tick": self.tick, "player": p, "money": self.money[p], "income": self.income[p],
                "my_base_hp": th(p), "enemy_base_hp": th(1 - p),
                "my_units": [up(u) for u in self.units if u["owner"] == p],
                "enemy_units": [up(u) for u in self.units if u["owner"] != p],
                "available_actions": ["build", "upgrade", "train", "deploy", "wait"],
                "map": {"width": self.sc.width, "height": self.sc.height},
                "my_buildings": [pub(b) for b in self.buildings if b["owner"] == p],
                "enemy_buildings": [pub(b) for b in self.buildings if b["owner"] != p],
                "trained": self.trained[p]}

    def _occupied(self, x, y):
        return any(b["x"] == x and b["y"] == y for b in self.buildings)

    def act(self, p, action):
        seq = len(self.actions)  # この行動が actions に入る添字
        errs = validate_action(action, "clash")
        reason = None
        if errs:
            name = action.get("action") if isinstance(action, dict) else None
            reason = ("unknown_action" if name not in ("build", "upgrade", "train", "deploy", "wait")
                      else "unknown_building" if name == "build" and action.get("building") not in BUILD
                      else "unknown_unit" if name in ("train", "deploy") and action.get("unit") not in UNIT
                      else "bad_params")
            if not isinstance(action, dict):
                action = {"action": "wait"}
        else:
            name = action["action"]
            if name == "build" and action["building"] not in BUILD:
                reason = "unknown_building"  # 契約の形式は通るが、モックの表に無い建物(0.3 の barracks)
            elif name == "build":
                x, y = action["x"], action["y"]
                cost = BUILD[action["building"]][1]
                if not (0 <= x < self.sc.width and 0 <= y < self.sc.height) or not self._own_half(p, x):
                    reason = "out_of_bounds"
                elif self._occupied(x, y):
                    reason = "occupied"
                elif self.money[p] < cost:
                    reason = "insufficient_money"
                else:
                    self.money[p] -= cost
                    b = self._add_building(p, action["building"], x, y, BUILD[action["building"]][0], seq)
                    self.total_hp[p] += b["hp"]
                    if b["type"] == "mine":
                        self.income[p] += MINE_INCOME
                    self.log("build", {"action_seq": seq, "building_id": b["id"]},
                             player=p, building=b["type"], id=b["id"], x=x, y=y)
            elif name == "upgrade":
                b = next((b for b in self.buildings if b["id"] == action["building_id"] and b["owner"] == p), None)
                if b is None:
                    reason = "not_found"
                elif b["level"] >= MAX_LEVEL:
                    reason = "max_level"
                elif self.money[p] < upgrade_cost(b["level"]):
                    reason = "insufficient_money"
                else:
                    self.money[p] -= upgrade_cost(b["level"])
                    b["level"] += 1
                    b["hp"] += UPGRADE_HP_GAIN
                    self.total_hp[p] += UPGRADE_HP_GAIN
                    self.log("upgrade", {"action_seq": seq, "building_id": b["id"]},
                             player=p, id=b["id"], level=b["level"])
            elif name == "train":
                if self.money[p] < UNIT[action["unit"]][3]:
                    reason = "insufficient_money"
                else:
                    self.money[p] -= UNIT[action["unit"]][3]
                    self.trained[p] += 1
                    self.log("train", {"action_seq": seq}, player=p, unit=action["unit"])
            elif name == "deploy":
                x, y = action["x"], action["y"]
                if self.trained[p] <= 0:
                    reason = "no_trained_unit"
                elif not (0 <= x < self.sc.width and 0 <= y < self.sc.height):
                    reason = "out_of_bounds"
                else:
                    self.trained[p] -= 1
                    u = {"id": self.next_id, "owner": p, "type": action["unit"], "x": x, "y": y,
                         "hp": UNIT[action["unit"]][0], "origin": seq}
                    self.next_id += 1
                    self.units.append(u)
                    self.log("deploy", {"action_seq": seq, "unit_id": u["id"]},
                             player=p, unit=u["type"], id=u["id"], x=x, y=y)
        self.actions.append({"tick": self.tick, "player": p, "action": action, "valid": reason is None,
                             "reason": reason or "ok"})
        if reason:
            self.log("invalid_action", {"action_seq": seq}, player=p, reason=reason)

    def _hit_building(self, u, b, dmg):
        attacker_owner = u["owner"]
        cause = {"action_seq": u["origin"], "unit_id": u["id"]}
        real = min(dmg, b["hp"])
        b["hp"] -= real
        self.damage_dealt[attacker_owner] += real
        self.log("hit", cause, player=attacker_owner, target_player=b["owner"], damage=real, target_id=b["id"])
        if b["hp"] <= 0:
            self.log("destroyed", cause, player=attacker_owner, building=b["type"], id=b["id"])

    def step(self):
        self.tick += 1
        if self.tick % INCOME_EVERY == 0:
            for p in (0, 1):
                self.money[p] = min(MONEY_CAP, self.money[p] + self.income[p])
        # ユニットの行動
        for u in self.units:
            targets = [b for b in self.buildings if b["owner"] != u["owner"] and b["hp"] > 0]
            if not targets:
                continue
            t = min(targets, key=lambda b: (abs(b["x"] - u["x"]) + abs(b["y"] - u["y"]), b["id"]))
            dist = abs(t["x"] - u["x"]) + abs(t["y"] - u["y"])
            if dist <= UNIT[u["type"]][2]:
                self._hit_building(u, t, UNIT[u["type"]][1])
            elif t["x"] != u["x"]:
                u["x"] += 1 if t["x"] > u["x"] else -1
            else:
                u["y"] += 1 if t["y"] > u["y"] else -1
        # 塔の攻撃
        if self.tick % TOWER_EVERY == 0:
            for b in self.buildings:
                if b["type"] != "tower" or b["hp"] <= 0:
                    continue
                foes = [u for u in self.units if u["owner"] != b["owner"] and u["hp"] > 0
                        and abs(u["x"] - b["x"]) + abs(u["y"] - b["y"]) <= TOWER_RANGE]
                if foes:
                    u = min(foes, key=lambda u: (abs(u["x"] - b["x"]) + abs(u["y"] - b["y"]), u["id"]))
                    dmg = TOWER_DMG + 2 * (b["level"] - 1)
                    real = min(dmg, u["hp"])
                    u["hp"] -= real
                    self.damage_dealt[b["owner"]] += real
                    self.log("hit", {"action_seq": b["origin"], "building_id": b["id"]},
                             player=b["owner"], target_player=u["owner"], damage=real, target_id=u["id"])
        for u in [u for u in self.units if u["hp"] <= 0]:
            self.log("death", {"action_seq": u["origin"], "unit_id": u["id"]},
                     player=u["owner"], unit=u["type"])
        self.units = [u for u in self.units if u["hp"] > 0]
        self.buildings = [b for b in self.buildings if b["hp"] > 0 or b["type"] == "town_hall"]

    def _town_hp(self, p):
        return next((b["hp"] for b in self.buildings if b["owner"] == p and b["type"] == "town_hall"), 0)

    def destruction_pct(self):
        out = []
        for p in (0, 1):
            alive = sum(b["hp"] for b in self.buildings if b["owner"] == p)
            out.append(int(round(100 * (1 - alive / self.total_hp[p]))) if self.total_hp[p] else 0)
        return out

    def snapshot(self):
        self.states.append({
            "tick": self.tick, "money": list(self.money),
            "base_hp": [self._town_hp(0), self._town_hp(1)],
            "units": [{k: u[k] for k in ("id", "owner", "type", "x", "y", "hp")} for u in self.units],
            "buildings": [{k: b[k] for k in ("id", "owner", "type", "x", "y", "hp", "level")}
                          for b in self.buildings]})

    def finished(self):
        return self.tick >= self.sc.max_ticks or min(self._town_hp(0), self._town_hp(1)) <= 0

    def summary(self):
        d = self.destruction_pct()
        t = [self._town_hp(0), self._town_hp(1)]
        if t[0] <= 0 < t[1]:
            w = 1
        elif t[1] <= 0 < t[0]:
            w = 0
        elif d[0] == d[1]:
            w = None
        else:
            w = 0 if d[1] > d[0] else 1  # 相手の破壊率が高い方が勝ち
        n = len(self.actions)
        bad = sum(not a["valid"] for a in self.actions)
        return {"schema_version": SCHEMA_VERSION, "game": "clash", "winner": w, "ticks": self.tick,
                "seed": self.sc.seed, "destruction_pct": d, "money": list(self.money),
                "action_count": n, "invalid_actions": bad, "invalid_action_rate": round(bad / n, 4) if n else 0.0,
                "damage_dealt": list(self.damage_dealt)}


def _scenario(scenario):
    return SCENARIOS[scenario] if isinstance(scenario, str) else scenario


def catalog(scenario="basic"):
    """ルールの値の公開窓口。値はすべて行動の判定と同じ定数・関数から作る。"""
    sc = _scenario(scenario)
    return {
        "game": "clash",
        "money_cap": MONEY_CAP,
        "income_every": INCOME_EVERY,
        "max_ticks": sc.max_ticks,
        "interval": sc.interval,
        "units": {name: {"hp": hp, "damage": dmg, "range": rng, "train_cost": cost}
                  for name, (hp, dmg, rng, cost) in UNIT.items()},
        "buildings": {name: {"hp": hp, "cost": cost} for name, (hp, cost) in BUILD.items()},
        "town_hall_hp": TOWN_HP,
        "upgrade": {"cost_per_level": UPGRADE_COST_PER_LEVEL, "max_level": MAX_LEVEL, "hp_gain": UPGRADE_HP_GAIN},
        "mine_income": MINE_INCOME,
        "tower": {"damage": TOWER_DMG, "range": TOWER_RANGE, "every": TOWER_EVERY},
        "map": {"width": sc.width, "height": sc.height},
        "build_x_range": [build_x_range(sc.width, p) for p in (0, 1)],
    }


class Match:
    """判断1回・1tickずつ進められる試合。試合ループの規則はここだけに置き、run_match はこれを回す。

    使い方: finished() が偽の間、at_decision_point() なら両陣営の observe → 陣営ごとに
    open_decision → (decide。例外なら record_bot_error)→ apply。続いて advance()。最後に finish()。
    """

    def __init__(self, scenario, provenance=False):
        self.scenario = _scenario(scenario)
        self.provenance = provenance
        self._arena = ClashArena(self.scenario, provenance)
        self._arena.snapshot()
        self._applied = set()      # この tick で apply 済みの陣営
        self._mark = None          # open_decision の (events の長さ, money)
        self._stopped = False
        self._stopped_by = None
        self._result = None

    @property
    def tick(self):
        return self._arena.tick

    @property
    def events(self):
        return self._arena.events

    def finished(self):
        return self._stopped or self._result is not None or self._arena.finished()

    def at_decision_point(self):
        return (not self.finished() and self.tick % self.scenario.interval == 0
                and len(self._applied) < 2)

    def observe(self, player):
        return self._arena.observe(player)

    def open_decision(self, player):
        self._mark = (player, len(self._arena.events), self._arena.money[player])

    def record_bot_error(self, player, error):
        # 判断の処理中のイベントなので、この判断で追加される行動の添字を由来にする
        self._arena.log("bot_error", {"action_seq": len(self._arena.actions)},
                         player=player, error=f"{type(error).__name__}: {str(error)[:200]}")

    def apply(self, player, action):
        """判断点でのみ、各陣営1回だけ呼べる(それ以外は RuntimeError)。"""
        if not self.at_decision_point() or player in self._applied:
            raise RuntimeError(f"apply は判断点で各陣営1回だけ呼べる(tick={self.tick}, player={player})")
        a = self._arena
        if self._mark is not None and self._mark[0] == player:
            _, n0, m0 = self._mark
        else:
            n0, m0 = len(a.events), a.money[player]
        self._mark = None
        a.act(player, action)
        self._applied.add(player)
        rec = a.actions[-1]
        return {"tick": rec["tick"], "player": player, "action": rec["action"], "valid": rec["valid"],
                "reason": rec["reason"], "money_before": m0, "money_after": a.money[player],
                "events": a.events[n0:], "action_seq": len(a.actions) - 1}

    def advance(self):
        if self.finished():
            return []
        a = self._arena
        n = len(a.events)
        a.step()
        if a.tick % self.scenario.state_interval == 0:
            a.snapshot()
        self._applied = set()
        self._mark = None
        return a.events[n:]

    def stop(self, player):
        if self._stopped or self._result is not None:
            return
        self._stopped = True
        self._stopped_by = player

    def finish(self):
        if self._result is not None:
            return self._result
        a = self._arena
        if a.states[-1]["tick"] != a.tick:
            a.snapshot()
        summ = a.summary()
        if not self._stopped:
            extra = {}
        elif self._stopped_by is None:
            extra = {"aborted": True}
        else:
            extra = {"stopped_by": self._stopped_by}
        a.log("match_end", winner=summ["winner"], ticks=summ["ticks"], destruction_pct=summ["destruction_pct"],
              **extra)
        self._result = MatchResult(self.scenario, a.events, a.states, summ, a.actions,
                                   self._stopped_by if self._stopped else None)
        return self._result


def run_match(bots, scenario="basic"):
    """bots は decide(obs) を持つ2体。任意のフック(すべて省略可):
    on_events(events) -- 判断の直前に、前回の通知以降のイベントを渡す
    on_action_result(result) -- 行動の処理直後に、行動結果(tick, player, action, valid, reason,
        money_before, money_after, events, action_seq)を渡す
    stop_requested() -- decide の直後に呼ぶ。真なら行動を処理せずに試合を打ち切る(stopped_by に記録)
    各陣営が on_events と on_action_result で受け取るイベントを順に連結すると、イベント列の先頭部分に一致する。
    """
    m = Match(scenario)
    cursor = [0, 0]
    while not m.finished():
        if m.at_decision_point():
            obs = [m.observe(p) for p in (0, 1)]
            for p in (0, 1):
                bot = bots[p]
                on_events = getattr(bot, "on_events", None)
                if on_events is not None:
                    on_events(m.events[cursor[p]:])
                    cursor[p] = len(m.events)
                # decide の例外で記録される bot_error も行動結果のイベントとして渡すため、ここで区切る
                m.open_decision(p)
                try:
                    action = bot.decide(obs[p])
                except Exception as e:
                    m.record_bot_error(p, e)
                    action = {"action": "wait"}
                stop = getattr(bot, "stop_requested", None)
                if stop is not None and stop():
                    m.stop(p)
                    break
                result = m.apply(p, action)
                on_result = getattr(bot, "on_action_result", None)
                if on_result is not None:
                    on_result(result)
                    cursor[p] = len(m.events)
            if m.finished():
                break
        m.advance()
    return m.finish()
