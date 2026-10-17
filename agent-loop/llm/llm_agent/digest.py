"""契約のイベントを自陣から見た短い日本語の1行にする。

陣営は「味方」「敵」で表し、ユニット・建物・無効理由は日本語の名前の表で表す(契約の語彙を網羅。
未知の語は語のまま)。値はイベントの項目をそのまま写し、計算しない。
ユニット・建物の日本語の名前は play-console の表示と同じ(ボット本体は play-console を読み込まない)。
"""

UNIT_NAMES = {
    "battlecats": {"swordsman": "剣士", "shield": "盾兵", "archer": "弓兵"},
    "clash": {"soldier": "兵士", "archer": "弓兵"},
}

BUILDING_NAMES = {"town_hall": "タウンホール", "tower": "防衛塔", "mine": "鉱山", "wall": "壁", "barracks": "兵舎"}

# 無効理由の短い名前(契約の INVALID_REASONS と1対1)
REASON_NAMES = {
    "unknown_action": "知らない行動",
    "unknown_unit": "知らないユニット",
    "unknown_building": "建てられない建物",
    "bad_params": "引数の誤り",
    "insufficient_money": "資金不足",
    "unit_limit": "ユニット数の上限",
    "income_cap": "収入の上限",
    "out_of_bounds": "範囲外",
    "occupied": "建物があるマス",
    "max_level": "最大レベル",
    "no_trained_unit": "訓練済みのユニットなし",
    "not_found": "建物が見つからない",
    "spawn_cooldown": "召喚のクールタイム中",
    "no_barracks": "兵舎なし",
    "building_limit": "建物数の上限",
}

ERROR_MAX_CHARS = 60
_KIND_NAMES = {"unit": "ユニット", "building": "建物"}
NOT_DIGESTED = ("match_end",)


def _side(player, me):
    return "味方" if player == me else "敵"


def _unit(game, kind):
    return UNIT_NAMES.get(game, {}).get(kind, str(kind))


def _building(kind):
    return BUILDING_NAMES.get(kind, str(kind))


def _id(ev, key="id"):
    return f"(id{ev[key]})" if key in ev else ""


def _bc_hit(ev, game, me):
    return (f"{_side(ev['player'], me)}の{_unit(game, ev['unit'])}{_id(ev)}が"
            f"{_side(ev['target_player'], me)}の{_unit(game, ev['target'])}{_id(ev, 'target_id')}に"
            f"{ev['damage']}ダメージ")


def _clash_hit(ev, game, me):
    attacker = ev.get("attacker")
    if attacker == "unit" and "unit" in ev:
        who = f"{_side(ev['player'], me)}の{_unit(game, ev['unit'])}{_id(ev)}"
    elif attacker == "building" and "building" in ev:
        who = f"{_side(ev['player'], me)}の{_building(ev['building'])}{_id(ev)}"
    else:
        who = _side(ev["player"], me)
    target = _KIND_NAMES.get(ev.get("target"), "")
    whom = f"{target}(id{ev['target_id']})" if target else f"id{ev['target_id']}"
    return f"{who}が{_side(ev['target_player'], me)}の{whom}に{ev['damage']}ダメージ"


def _destroyed(ev, game, me):
    owner = ev.get("owner", 1 - ev["player"])
    return f"{_side(ev['player'], me)}が{_side(owner, me)}の{_building(ev['building'])}{_id(ev)}を破壊"


def _upgrade(ev, game, me):
    name = _building(ev["building"]) if "building" in ev else "建物"
    return f"{_side(ev['player'], me)}が{name}(id{ev['id']})をレベル{ev['level']}に強化"


def _bot_error(ev, game, me):
    text = " ".join(str(ev["error"]).split())[:ERROR_MAX_CHARS]
    return f"{_side(ev['player'], me)}のボットがエラーで待機({text})"


_COMMON = {
    "invalid_action": lambda ev, g, me:
        f"{_side(ev['player'], me)}の行動が無効: {REASON_NAMES.get(ev['reason'], str(ev['reason']))}",
    "bot_error": _bot_error,
}

_TEXT = {
    "battlecats": {
        "spawn": lambda ev, g, me: f"{_side(ev['player'], me)}が{_unit(g, ev['unit'])}を召喚{_id(ev)}",
        "upgrade_income": lambda ev, g, me: f"{_side(ev['player'], me)}が収入アップ(収入 {ev['income']})",
        "hit": _bc_hit,
        "base_hit": lambda ev, g, me:
            (f"{_side(ev['player'], me)}のユニット{_id(ev)}が{_side(ev['target_player'], me)}の基地に"
             f"{ev['damage']}ダメージ(基地HP {ev['hp']})"),
        "death": lambda ev, g, me: f"{_side(ev['player'], me)}の{_unit(g, ev['unit'])}{_id(ev)}が倒された",
        **_COMMON,
    },
    "clash": {
        "build": lambda ev, g, me:
            f"{_side(ev['player'], me)}が{_building(ev['building'])}(id{ev['id']})を({ev['x']},{ev['y']})に建設",
        "upgrade": _upgrade,
        "train": lambda ev, g, me: f"{_side(ev['player'], me)}が{_unit(g, ev['unit'])}を訓練",
        "deploy": lambda ev, g, me:
            f"{_side(ev['player'], me)}が{_unit(g, ev['unit'])}(id{ev['id']})を({ev['x']},{ev['y']})に出撃",
        "hit": _clash_hit,
        "destroyed": _destroyed,
        "death": lambda ev, g, me: f"{_side(ev['player'], me)}の{_unit(g, ev['unit'])}{_id(ev)}が倒された",
        **_COMMON,
    },
}


def digest_event(event, game, me):
    """イベントを自陣(me)から見た1行(先頭は t<tick>)にする。要約しない種類(match_end など)は None。"""
    kind = event.get("event")
    if kind in NOT_DIGESTED:
        return None
    fmt = _TEXT.get(game, {}).get(kind)
    prefix = f"t{event.get('tick')} "
    if fmt is None:
        return prefix + str(kind)
    try:
        return prefix + fmt(event, game, me)
    except (KeyError, TypeError):  # 必須項目の欠けたイベントは種類だけ示す
        return prefix + str(kind)
