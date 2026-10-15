"""サマリーの追加指標の集計(要件 2.9, 6.4, 6.5、設計 Metrics)。

試合中の出来事(収入・召喚・収入アップ・攻撃・撃破・無効な行動)を通知で受け取り、
extras(end_reason) で契約のサマリーの省略可能な追加指標を返す。
与ダメージは呼び出し側が渡す実ダメージ(実際に減ったHP)をそのまま足す。
"""
from . import rules

END_REASONS = ("base_destroyed", "max_ticks", "stopped", "aborted")
STAT_KEYS = ("spawned", "lost", "kills", "damage_dealt", "damage_taken")


class MetricsRecorder:
    def __init__(self) -> None:
        self.base_damage = [0, 0]
        self.unit_damage = [0, 0]
        self.earned = [0, 0]
        self.spent = [0, 0]
        self.spawned = [0, 0]
        self.lost = [0, 0]
        self.kills = [0, 0]
        self.invalid = [{}, {}]
        self.unit_stats = [{k: dict.fromkeys(STAT_KEYS, 0) for k in rules.UNITS} for _ in (0, 1)]

    def on_income(self, player: int, amount: int) -> None:
        """収入で実際に増えた額。"""
        self.earned[player] += amount

    def on_spawn(self, player: int, unit: str, cost: int) -> None:
        self.spent[player] += cost
        self.spawned[player] += 1
        self.unit_stats[player][unit]["spawned"] += 1

    def on_upgrade(self, player: int, cost: int) -> None:
        self.spent[player] += cost

    def on_hit(self, player: int, unit: str, target: str | None, damage: int) -> None:
        """player の unit が与えた実ダメージ。target が None なら相手の基地。"""
        self.unit_stats[player][unit]["damage_dealt"] += damage
        if target is None:
            self.base_damage[player] += damage
        else:
            self.unit_damage[player] += damage
            self.unit_stats[1 - player][target]["damage_taken"] += damage

    def on_death(self, owner: int, unit: str, killer_player: int, killer_unit: str) -> None:
        self.lost[owner] += 1
        self.unit_stats[owner][unit]["lost"] += 1
        self.kills[killer_player] += 1
        self.unit_stats[killer_player][killer_unit]["kills"] += 1

    def on_invalid(self, player: int, reason: str) -> None:
        self.invalid[player][reason] = self.invalid[player].get(reason, 0) + 1

    def extras(self, end_reason: str) -> dict:
        if end_reason not in END_REASONS:
            raise ValueError(f"終わり方 {end_reason!r} は使えません。選べる値: {', '.join(END_REASONS)}")

        def efficiency(p):
            if self.spent[p] == 0:
                return 0.0
            return round((self.base_damage[p] + self.unit_damage[p]) / self.spent[p], 4)

        return {
            "base_damage_dealt": list(self.base_damage),
            "unit_damage_dealt": list(self.unit_damage),
            "money_earned": list(self.earned),
            "money_spent": list(self.spent),
            "resource_efficiency": [efficiency(0), efficiency(1)],
            "units_spawned": list(self.spawned),
            "units_lost": list(self.lost),
            "kills": list(self.kills),
            "invalid_reasons": [{r: n for r, n in d.items() if n} for d in self.invalid],
            "unit_stats": [{k: dict(s) for k, s in ps.items()} for ps in self.unit_stats],
            "end_reason": end_reason,
        }
