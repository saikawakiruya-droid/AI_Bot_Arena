"""サマリーの追加指標と破壊率の集計(要件 7.3, 7.4, 11.4, 11.5、設計 Metrics)。

MetricsRecorder: 試合中の出来事(収入・支出・出撃・攻撃・撃破・破壊・無効な行動)を通知で受け取り、
extras(end_reason) で契約 0.3 のサマリーの省略可能な追加指標を返す。
与ダメージは呼び出し側が渡す実ダメージ(実際に減ったHP)をそのまま足す。
防衛塔の与ダメージ・撃破は陣営の合計には入れ、ユニット種類ごとの戦績には入れない。

DestructionLedger: 壁を除く建物の「建てた分の最大HPの合計」と「失ったHP」。比較は丸める前の Fraction で行う。
"""
from fractions import Fraction

from . import rules

END_REASONS = ("base_destroyed", "max_ticks", "stopped", "aborted")
STAT_KEYS = ("spawned", "lost", "kills", "damage_dealt", "damage_taken")
NOT_COUNTED = ("wall",)   # 破壊率に数えない建物


class MetricsRecorder:
    def __init__(self) -> None:
        self.base_damage = [0, 0]      # 建物への実ダメージ
        self.unit_damage = [0, 0]      # ユニットへの実ダメージ
        self.earned = [0, 0]
        self.spent = [0, 0]
        self.spawned = [0, 0]
        self.lost = [0, 0]
        self.kills = [0, 0]
        self.destroyed = [0, 0]        # 壊した建物の数
        self.invalid = [{}, {}]
        self.unit_stats = [{k: dict.fromkeys(STAT_KEYS, 0) for k in rules.UNITS} for _ in (0, 1)]

    def on_income(self, player: int, amount: int) -> None:
        """収入で実際に増えた額。"""
        self.earned[player] += amount

    def on_spend(self, player: int, amount: int) -> None:
        """建設・強化・訓練の費用。"""
        self.spent[player] += amount

    def on_deploy(self, player: int, unit: str) -> None:
        self.spawned[player] += 1
        self.unit_stats[player][unit]["spawned"] += 1

    def on_hit(self, player: int, attacker_type: str, attacker_kind: str,
               target_owner: int, target_kind: str, target_type: str, damage: int) -> None:
        """player の攻撃者(ユニットか防衛塔)が与えた実ダメージ。"""
        if target_kind == "building":
            self.base_damage[player] += damage
        else:
            self.unit_damage[player] += damage
            self.unit_stats[target_owner][target_type]["damage_taken"] += damage
        if attacker_kind == "unit":
            self.unit_stats[player][attacker_type]["damage_dealt"] += damage

    def on_death(self, owner: int, unit: str, killer_player: int, killer_type: str, killer_kind: str) -> None:
        self.lost[owner] += 1
        self.unit_stats[owner][unit]["lost"] += 1
        self.kills[killer_player] += 1
        if killer_kind == "unit":
            self.unit_stats[killer_player][killer_type]["kills"] += 1

    def on_destroyed(self, owner: int, building: str, by_player: int) -> None:
        self.destroyed[by_player] += 1

    def on_invalid(self, player: int, reason: str) -> None:
        self.invalid[player][reason] = self.invalid[player].get(reason, 0) + 1

    def damage_dealt(self) -> list[int]:
        """契約の必須の damage_dealt(建物とユニットへの実ダメージの合計。防衛塔の分を含む)。"""
        return [self.base_damage[p] + self.unit_damage[p] for p in (0, 1)]

    def extras(self, end_reason: str) -> dict:
        if end_reason not in END_REASONS:
            raise ValueError(f"終わり方 {end_reason!r} は使えません。選べる値: {', '.join(END_REASONS)}")
        total = self.damage_dealt()

        def efficiency(p):
            return 0.0 if self.spent[p] == 0 else round(total[p] / self.spent[p], 4)

        return {
            "base_damage_dealt": list(self.base_damage),
            "unit_damage_dealt": list(self.unit_damage),
            "money_earned": list(self.earned),
            "money_spent": list(self.spent),
            "resource_efficiency": [efficiency(0), efficiency(1)],
            "units_spawned": list(self.spawned),
            "units_lost": list(self.lost),
            "kills": list(self.kills),
            "buildings_destroyed": list(self.destroyed),
            "invalid_reasons": [{r: n for r, n in d.items() if n} for d in self.invalid],
            "unit_stats": [{k: dict(s) for k, s in ps.items()} for ps in self.unit_stats],
            "end_reason": end_reason,
        }


class DestructionLedger:
    """壁を除く建物の「最大HPの合計」と「失ったHP」(陣営ごと)。壊れた建物の分も残す。"""

    def __init__(self) -> None:
        self.max_hp = [0, 0]
        self.lost_hp = [0, 0]

    def on_built(self, owner: int, kind: str, max_hp: int) -> None:
        """初期のタウンホール・建設。"""
        if kind not in NOT_COUNTED:
            self.max_hp[owner] += max_hp

    def on_upgraded(self, owner: int, kind: str, gained_max_hp: int) -> None:
        if kind not in NOT_COUNTED:
            self.max_hp[owner] += gained_max_hp

    def on_damaged(self, owner: int, kind: str, damage: int) -> None:
        """owner の建物が受けた実ダメージ。"""
        if kind not in NOT_COUNTED:
            self.lost_hp[owner] += damage

    def ratio(self, owner: int) -> Fraction:
        """0〜1 の破壊率(丸める前。勝敗の比較に使う)。"""
        if self.max_hp[owner] == 0:
            return Fraction(0)
        return Fraction(self.lost_hp[owner], self.max_hp[owner])

    def pct(self) -> list[float]:
        """小数第1位の百分率 [陣営0, 陣営1]。"""
        return [round(float(self.ratio(p) * 100), 1) for p in (0, 1)]
