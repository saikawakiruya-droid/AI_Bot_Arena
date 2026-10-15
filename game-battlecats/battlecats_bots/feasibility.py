"""行動が実行可能かを、観測とカタログ(ルールの値)から判定する。

- wait は常に可
- spawn は 資金 >= 費用、自陣のユニット数 < 上限、spawn_cooldowns の残り(無ければ0)= 0
- upgrade_income は 資金 >= 費用 かつ 収入 < 上限
- 契約の形式に合わない行動は不可
- カタログに値が無い項目は判定しない(止めない)
"""
from arena_interface.validate import validate_action


def _get(d, *keys):
    """入れ子の辞書から値を取る。途中で無ければ None。"""
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _lacks(have, need):
    """have < need なら真。どちらかが判定できない値なら偽(止めない)。"""
    return isinstance(have, (int, float)) and isinstance(need, (int, float)) and have < need


def can_execute(action, observation, catalog):
    if validate_action(action, "battlecats"):
        return False
    name = action["action"]
    if name == "wait":
        return True
    money = observation.get("money")
    if name == "spawn":
        unit = action["unit"]
        if _lacks(money, _get(catalog, "units", unit, "cost")):
            return False
        limit = _get(catalog, "unit_limit")
        mine = observation.get("my_units")
        if isinstance(mine, list) and not _lacks(len(mine), limit) and isinstance(limit, (int, float)):
            return False
        remaining = _get(observation, "spawn_cooldowns", unit)
        return not (isinstance(remaining, (int, float)) and remaining > 0)
    # upgrade_income
    if _lacks(money, _get(catalog, "upgrade_income", "cost")):
        return False
    cap = _get(catalog, "upgrade_income", "cap")
    income = observation.get("income")
    if isinstance(cap, (int, float)) and isinstance(income, (int, float)) and income >= cap:
        return False
    return True
