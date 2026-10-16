"""行動が実行可能かを、観測とカタログ(ルールの値)から判定する(エンジンの判定の写し)。

- 契約の形式に合わない行動は不可、wait は常に可
- build: 盤面の内側かつ自陣の建設範囲(build_x_range)・空き(自分と敵の建物、map.obstacles)・
  建物数の上限(自分のタウンホールのレベルの town_hall.levels[].limits)・資金(buildings.<b>.cost)
- upgrade: 自分の建物にある・最大レベル未満・資金(そのレベルの upgrade_cost)
- train: 自分の兵舎がある・出撃中 + 訓練済み + 訓練中 < army_cap・資金(units.<u>.train_cost)
- deploy: その種類の訓練済み(trained_units、無ければ trained)> 0・盤面の内側かつ出撃範囲(deploy_x_range)・空き
- カタログ・観測に値が無い項目は判定しない(止めない)

エンジンは import せず、観測とカタログの辞書だけを使う。
"""
from arena_interface.validate import validate_action

GAME = "clash"


def _get(d, *keys):
    """入れ子の辞書・リストから値を取る。途中で無ければ None。"""
    for k in keys:
        if isinstance(d, dict):
            if k not in d:
                return None
        elif isinstance(d, list):
            if not (isinstance(k, int) and 0 <= k < len(d)):
                return None
        else:
            return None
        d = d[k]
    return d


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _lacks(have, need):
    """have < need なら真。どちらかが判定できない値なら偽(止めない)。"""
    return _num(have) and _num(need) and have < need


def _list(v):
    return v if isinstance(v, list) else []


def _in_board(x, y, observation):
    """盤面の外なら偽。盤面の大きさが分からなければ真。"""
    m = observation.get("map")
    w, h = _get(m, "width"), _get(m, "height")
    if _num(w) and not 0 <= x < w:
        return False
    if _num(h) and not 0 <= y < h:
        return False
    return True


def _in_x_range(x, catalog, key, player):
    """カタログの [x0, x1](両端を含む)の外なら偽。分からなければ真。"""
    rng = _get(catalog, key, player) if player in (0, 1) else None
    if not (isinstance(rng, list) and len(rng) == 2 and all(_num(v) for v in rng)):
        return True
    return rng[0] <= x <= rng[1]


def _occupied(x, y, observation):
    """建物(自分・敵)か地形のマスなら真。ユニットは使用中にしない。"""
    for side in ("my_buildings", "enemy_buildings"):
        for b in _list(observation.get(side)):
            if isinstance(b, dict) and b.get("x") == x and b.get("y") == y:
                return True
    for c in _list(_get(observation, "map", "obstacles")):
        if isinstance(c, list) and len(c) == 2 and c[0] == x and c[1] == y:
            return True
    return False


def _my_buildings(observation):
    return [b for b in _list(observation.get("my_buildings")) if isinstance(b, dict)]


def _town_hall_level(observation, catalog):
    """自分のタウンホールのレベルの値(catalog の town_hall.levels[]の要素)。分からなければ None。"""
    th = next((b for b in _my_buildings(observation) if b.get("type") == "town_hall"), None)
    level = _get(th, "level")
    if not (isinstance(level, int) and not isinstance(level, bool) and level >= 1):
        return None
    lv = _get(catalog, "town_hall", "levels", level - 1)
    return lv if isinstance(lv, dict) else None


def _trained_count(observation, unit=None):
    """訓練済みの数(unit を指定するとその種類)。trained_units が無ければ trained の合計。分からなければ None。"""
    by_type = observation.get("trained_units")
    if isinstance(by_type, dict):
        if unit is not None:
            n = by_type.get(unit, 0)
            return n if _num(n) else None
        vals = list(by_type.values())
        return sum(vals) if all(_num(n) for n in vals) else None
    total = observation.get("trained")
    return total if _num(total) else None


def _can_build(action, observation, catalog):
    kind, x, y = action["building"], action["x"], action["y"]
    if not _in_board(x, y, observation):
        return False
    if not _in_x_range(x, catalog, "build_x_range", observation.get("player")):
        return False
    if _occupied(x, y, observation):
        return False
    limit = _get(_town_hall_level(observation, catalog), "limits", kind)
    if _num(limit) and sum(1 for b in _my_buildings(observation) if b.get("type") == kind) >= limit:
        return False
    return not _lacks(observation.get("money"), _get(catalog, "buildings", kind, "cost"))


def _can_upgrade(action, observation, catalog):
    if "my_buildings" not in observation:
        return True  # 自分の建物が分からない(止めない)
    b =next((b for b in _my_buildings(observation) if b.get("id") == action["building_id"]), None)
    if b is None:
        return False
    level, kind = b.get("level"), b.get("type")
    if not (isinstance(level, int) and not isinstance(level, bool) and level >= 1):
        return True  # レベルが分からない(止めない)
    max_level = _get(catalog, "upgrade", "max_level")
    if _num(max_level) and level >= max_level:
        return False
    levels_key = ("town_hall", "levels") if kind == "town_hall" else ("buildings", kind, "levels")
    levels = _get(catalog, *levels_key)
    if isinstance(levels, list) and len(levels) >= level:
        cur = levels[level - 1]
        if isinstance(cur, dict) and "upgrade_cost" in cur:
            cost = cur["upgrade_cost"]
            if cost is None:  # 最大レベル
                return False
            return not _lacks(observation.get("money"), cost)
    return True


def _can_train(action, observation, catalog):
    if "my_buildings" in observation and not any(b.get("type") == "barracks" for b in _my_buildings(observation)):
        return False
    cap = _get(_town_hall_level(observation, catalog), "army_cap")
    if _num(cap):
        units = observation.get("my_units")
        trained = _trained_count(observation)
        training = observation.get("training")
        if isinstance(units, list) and trained is not None and isinstance(training, list):
            if len(units) + trained + len(training) >= cap:
                return False
        elif isinstance(units, list) and len(units) >= cap:
            return False
    return not _lacks(observation.get("money"), _get(catalog, "units", action["unit"], "train_cost"))


def _can_deploy(action, observation, catalog):
    n = _trained_count(observation, action["unit"])
    if n is not None and n <= 0:
        return False
    x, y = action["x"], action["y"]
    if not _in_board(x, y, observation):
        return False
    if not _in_x_range(x, catalog, "deploy_x_range", observation.get("player")):
        return False
    return not _occupied(x, y, observation)


def fit_to_board(catalog, observation):
    """カタログの範囲(建設・出撃)を観測の盤面の大きさに合わせたもの。

    盤面の幅がカタログの map.width と同じ(または分からない)なら catalog をそのまま返す。違えば
    (別のシナリオのカタログ)、建設範囲の幅をカタログの割合で盤面の幅に比例させ、出撃範囲を盤面の半分にした
    新しい辞書を返す(範囲は x の向きにしか依存しないので、高さは盤面のものに置き換えるだけ)。
    """
    if not isinstance(catalog, dict):
        return catalog
    w, h = _get(observation, "map", "width"), _get(observation, "map", "height")
    cat_w = _get(catalog, "map", "width")
    if not (_num(w) and _num(cat_w)) or w == cat_w or w <= 0 or cat_w <= 0:
        return catalog
    rng = _get(catalog, "build_x_range", 0)
    end = rng[1] if isinstance(rng, list) and len(rng) == 2 and _num(rng[1]) else cat_w * 2 // 5 - 1
    depth = max(1, (end + 1) * w // cat_w)
    half = w // 2
    out = dict(catalog)
    out["map"] = {"width": w, "height": h if _num(h) else _get(catalog, "map", "height")}
    out["build_x_range"] = [[0, depth - 1], [w - depth, w - 1]]
    out["deploy_x_range"] = [[0, half - 1], [half, w - 1]]
    return out


_CHECKS = {"build": _can_build, "upgrade": _can_upgrade, "train": _can_train, "deploy": _can_deploy}


def can_execute(action, observation, catalog):
    """行動が観測の状態で実行可能なら真。形式の誤りは偽、wait は真。"""
    if validate_action(action, GAME):
        return False
    name = action["action"]
    if name == "wait":
        return True
    observation = observation if isinstance(observation, dict) else {}
    catalog = catalog if isinstance(catalog, dict) else {}
    return _CHECKS[name](action, observation, catalog)
