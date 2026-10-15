"""簡易ルールのダミーエンジン。本物の戦闘計算は持たない。

モックの簡略化(本物のエンジンとの差):
- ユニット同士は戦わない。基地に到達したユニットだけが基地を攻撃する
- ユニットの出現位置にだけ乱数(seed)を使う(seedで結果が変わることの確認用)
- 状態ログは state_interval tick ごと(最初と最後を含む)に出す
"""
import random
from dataclasses import dataclass, field

from arena_interface import SCHEMA_VERSION
from arena_interface.replay import build_replay
from arena_interface.validate import validate_action

#            cost, hp, speed, base_damage
STATS = {"swordsman": (50, 90, 2, 10), "shield": (100, 220, 1, 6), "archer": (150, 65, 2, 12)}
UNIT_LIMIT = 30
INCOME_CAP = 30
BASE_ATTACK_EVERY = 5
MONEY_CAP = 1000    # 収入の加算で到達できる資金の上限(上限以上の資金は収入で変えない)
INCOME_EVERY = 5    # 収入を加算する間隔(tick)
UPGRADE_INCOME_COST = 200  # 収入アップのコスト
UPGRADE_INCOME_STEP = 5    # 収入アップ1回の増分
LANE_LENGTH = 100   # レーン長。先手の基地は位置 LANE_LENGTH - 1、後手の基地は位置 1


@dataclass
class Scenario:
    name: str
    seed: int = 1
    max_ticks: int = 400
    interval: int = 5
    state_interval: int = 10
    start_money: int = 150
    base_hp: int = 1000


SCENARIOS = {
    "basic": Scenario("basic", seed=1, max_ticks=400),
    "short": Scenario("short", seed=2, max_ticks=20),
    "decisive": Scenario("decisive", seed=3, max_ticks=400, base_hp=120),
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
        return build_replay("battlecats", self.scenario.seed, self.events, self.states, self.summary,
                            {"scenario": self.scenario.name})


class MockArena:
    def __init__(self, scenario, provenance=False):
        self.sc = scenario
        self.provenance = provenance  # 真のときだけイベントに由来(cause)を付ける
        self.rng = random.Random(scenario.seed)
        self.tick = 0
        self.money = [scenario.start_money] * 2
        self.income = [10, 10]
        self.base_hp = [scenario.base_hp] * 2
        self.units = []  # dict: id, owner, type, position, hp, origin(生成元の行動番号。外へは出さない)
        self.next_id = 1
        self.events, self.states, self.actions = [], [], []
        self.damage_dealt = [0, 0]

    def log(self, kind, cause=None, **kw):
        """cause はイベントの由来 {"action_seq": int | None, "unit_id"?: int}。provenance のときだけ付ける。"""
        ev = {"tick": self.tick, "event": kind, **kw}
        if self.provenance:
            ev["cause"] = cause if cause is not None else {"action_seq": None}
        self.events.append(ev)

    def observe(self, player):
        mine = [self._pub(u) for u in self.units if u["owner"] == player]
        theirs = [self._pub(u) for u in self.units if u["owner"] != player]
        return {"game": "battlecats", "tick": self.tick, "player": player, "money": self.money[player],
                "income": self.income[player], "my_base_hp": self.base_hp[player],
                "enemy_base_hp": self.base_hp[1 - player], "my_units": mine, "enemy_units": theirs,
                "available_actions": ["spawn", "upgrade_income", "wait"]}

    @staticmethod
    def _pub(u):
        return {"id": u["id"], "type": u["type"], "position": u["position"], "hp": u["hp"]}

    def act(self, player, action):
        seq = len(self.actions)  # この行動が actions に入る添字
        errs = validate_action(action, "battlecats")
        reason = None
        if errs:
            name = action.get("action") if isinstance(action, dict) else None
            reason = ("unknown_action" if name not in ("spawn", "upgrade_income", "wait")
                      else "unknown_unit" if name == "spawn" else "bad_params")
            if not isinstance(action, dict):
                action = {"action": "wait"}
        elif action["action"] == "spawn":
            cost = STATS[action["unit"]][0]
            if self.money[player] < cost:
                reason = "insufficient_money"
            elif sum(u["owner"] == player for u in self.units) >= UNIT_LIMIT:
                reason = "unit_limit"
            else:
                self.money[player] -= cost
                start = 5 if player == 0 else LANE_LENGTH - 5
                pos = start + (self.rng.randint(0, 2) if player == 0 else -self.rng.randint(0, 2))
                uid = self.next_id
                self.next_id += 1
                self.units.append({"id": uid, "owner": player, "type": action["unit"], "position": pos,
                                   "hp": STATS[action["unit"]][1], "origin": seq})
                self.log("spawn", cause={"action_seq": seq, "unit_id": uid}, player=player, unit=action["unit"],
                         id=uid)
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
            self.log("invalid_action", cause={"action_seq": seq}, player=player, reason=reason)

    def step(self):
        self.tick += 1
        if self.tick % INCOME_EVERY == 0:
            for p in (0, 1):
                if self.money[p] < MONEY_CAP:
                    self.money[p] = min(MONEY_CAP, self.money[p] + self.income[p])
        for u in self.units:
            sp, dmg = STATS[u["type"]][2], STATS[u["type"]][3]
            at_base = u["position"] >= LANE_LENGTH - 1 if u["owner"] == 0 else u["position"] <= 1
            if not at_base:
                step = sp if u["owner"] == 0 else -sp
                u["position"] = max(1, min(LANE_LENGTH - 1, u["position"] + step))
            elif self.tick % BASE_ATTACK_EVERY == 0:
                tgt = 1 - u["owner"]
                real = min(dmg, self.base_hp[tgt])
                self.base_hp[tgt] -= real
                self.damage_dealt[u["owner"]] += real
                self.log("base_hit", cause={"action_seq": u["origin"], "unit_id": u["id"]}, player=u["owner"], target_player=tgt, damage=real, hp=self.base_hp[tgt])

    def snapshot(self):
        self.states.append({"tick": self.tick, "money": list(self.money), "base_hp": list(self.base_hp),
                            "units": [{"id": u["id"], "owner": u["owner"], "type": u["type"],
                                       "position": u["position"], "hp": u["hp"]} for u in self.units]})

    def finished(self):
        return self.tick >= self.sc.max_ticks or min(self.base_hp) <= 0

    def summary(self):
        w = None if self.base_hp[0] == self.base_hp[1] else (0 if self.base_hp[0] > self.base_hp[1] else 1)
        n = len(self.actions)
        bad = sum(not a["valid"] for a in self.actions)
        return {"schema_version": SCHEMA_VERSION, "game": "battlecats", "winner": w, "ticks": self.tick,
                "seed": self.sc.seed, "base_hp": list(self.base_hp), "money": list(self.money),
                "action_count": n, "invalid_actions": bad, "invalid_action_rate": round(bad / n, 4) if n else 0.0,
                "damage_dealt": list(self.damage_dealt)}


def _scenario(scenario):
    return SCENARIOS[scenario] if isinstance(scenario, str) else scenario


def catalog(scenario="basic"):
    """ルールの値の公開窓口。値はすべて行動の判定と同じ定数から作る。"""
    sc = _scenario(scenario)
    return {
        "game": "battlecats",
        "money_cap": MONEY_CAP,
        "income_every": INCOME_EVERY,
        "max_ticks": sc.max_ticks,
        "interval": sc.interval,
        "units": {name: {"cost": c, "hp": hp, "speed": sp, "base_damage": dmg}
                  for name, (c, hp, sp, dmg) in STATS.items()},
        "unit_limit": UNIT_LIMIT,
        "upgrade_income": {"cost": UPGRADE_INCOME_COST, "step": UPGRADE_INCOME_STEP, "cap": INCOME_CAP},
        "lane_length": LANE_LENGTH,
        "base_attack_every": BASE_ATTACK_EVERY,
    }


class Match:
    """判断1回・1tickずつ進められる試合。試合ループの規則はここだけに持つ(run_match はこれを回すだけ)。

    使い方: finished() でない間、at_decision_point() なら両陣営の observe → 陣営ごとに
    open_decision → (例外なら record_bot_error)→ apply。続いて advance()。最後に finish()。
    """

    def __init__(self, scenario, provenance=False):
        self.scenario = _scenario(scenario)
        self.provenance = provenance
        self._arena = MockArena(self.scenario, provenance)
        self._arena.snapshot()
        self._applied = set()      # この tick で行動を適用した陣営
        self._mark = None          # open_decision の時点の (陣営, イベント数, 資金)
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
        # finish 後は返した MatchResult とリストを共有するため、以降の進行・適用を止める
        return self._stopped or self._result is not None or self._arena.finished()

    def at_decision_point(self):
        return (not self.finished() and self.tick % self.scenario.interval == 0
                and len(self._applied) < 2)

    def observe(self, player):
        return self._arena.observe(player)

    def open_decision(self, player):
        """判断の区切り。行動結果に含めるイベントと money_before の起点を記録する。"""
        self._mark = (player, len(self._arena.events), self._arena.money[player])

    def record_bot_error(self, player, error):
        # 由来はこの判断で追加される行動(stop で打ち切られた場合、その行動は存在しない)
        self._arena.log("bot_error", cause={"action_seq": len(self._arena.actions)}, player=player, error=f"{type(error).__name__}: {str(error)[:200]}")

    def apply(self, player, action):
        if not self.at_decision_point() or player in self._applied:
            raise RuntimeError(f"tick {self.tick} で陣営 {player} の行動は適用できない")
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
        """1tick 進め、state_interval の倍数なら snapshot する。この tick で起きたイベントを返す。終了後は何もせず [] を返す。"""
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
        """打ち切り。player は投了した陣営、None は外部からの打ち切り。"""
        if self._result is not None or self._stopped:
            return
        self._stopped = True
        self._stopped_by = player

    def finish(self):
        """冪等。最後の snapshot(必要時)・summary・match_end を記録して MatchResult を返す。"""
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
        a.log("match_end", cause={"action_seq": None}, winner=summ["winner"], ticks=summ["ticks"], base_hp=summ["base_hp"], **extra)
        self._result = MatchResult(self.scenario, a.events, a.states, summ, a.actions, self._stopped_by)
        return self._result


def run_match(bots, scenario="basic"):
    """bots は decide(obs) を持つ2体。任意のフック(すべて省略可):
    on_events(events) -- 判断の直前に、前回の通知以降のイベントを渡す
    on_action_result(result) -- 行動の処理直後に、行動結果(tick, player, action, valid, reason,
        money_before, money_after, events, action_seq)を渡す
    stop_requested() -- decide の直後に呼ぶ。真なら行動を処理せずに試合を打ち切る(stopped_by に記録)
    各陣営が on_events と on_action_result で受け取るイベントを順に連結すると、イベント列の先頭部分に一致する。
    試合の進行は Match が持ち、ここではフックとカーソルの管理だけを行う。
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
                except Exception as e:  # 本物のエンジンも落とさず待機に置換する想定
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
