"""日本語のメッセージカタログと、行動結果・イベント・試合結果・ヘルプの文章化。

カタログのキーは契約(arena_interface.validate の UNITS・BUILDINGS・ACTIONS・INVALID_REASONS・
EVENTS・COMMON_EVENTS)の語彙と1対1に対応する(網羅はテストで確かめる)。
文章に埋め込む値は、エンジンが渡したもの(観測・行動結果・イベント・サマリー・カタログ)だけから得る。
"""

UNIT_NAMES = {
    "battlecats": {"swordsman": "剣士", "shield": "盾兵", "archer": "弓兵"},
    "clash": {"soldier": "兵士", "archer": "弓兵"},
}

BUILDING_NAMES = {"town_hall": "タウンホール", "tower": "防衛塔", "mine": "鉱山", "wall": "壁"}

ACTION_TEXT = {
    "battlecats": {"spawn": "召喚", "upgrade_income": "収入アップ", "wait": "待機"},
    "clash": {"build": "建設", "upgrade": "強化", "train": "訓練", "deploy": "出撃", "wait": "待機"},
}

# 無効理由の説明(値なしで使える文)
REASON_TEXT = {
    "unknown_action": "知らない行動です",
    "unknown_unit": "知らないユニットの種類です",
    "unknown_building": "建てられない建物の種類です",
    "bad_params": "行動の引数が正しくありません",
    "insufficient_money": "資金が足りません",
    "unit_limit": "ユニット数が上限に達しています",
    "income_cap": "収入が上限に達しています",
    "out_of_bounds": "範囲の外です",
    "occupied": "そのマスにはすでに建物があります",
    "max_level": "建物はすでに最大レベルです",
    "no_trained_unit": "訓練済みのユニットがありません",
    "not_found": "指定した建物が見つかりません(自分の建物のIDを指定してください)",
}

# 無効理由の補足(値が得られたときだけ REASON_TEXT の後ろに足す。str.format の名前つき引数)
REASON_DETAIL = {
    "insufficient_money": "(必要 {need}円、所持 {have}円)",
    "unit_limit": "(上限 {limit}体)",
    "income_cap": "(上限 {cap})",
    "out_of_bounds": "(建設できる範囲は x={x0}〜{x1}、y=0〜{ymax}。盤面は 幅{width}×高さ{height})",
    "max_level": "(最大レベル {max_level})",
}
# 出撃の範囲外(建設範囲は関係ない)で使う、盤面の大きさだけの補足
BOARD_DETAIL = "(盤面は 幅{width}×高さ{height}、x=0〜{xmax}、y=0〜{ymax})"

# イベントの要約表現(str.format の名前つき引数。イベントの項目と、要約で足す派生値を使う)
# hit / base_hit は件数(count)と合計ダメージ(damage)でまとめた形
_COMMON_EVENT_TEXT = {
    "invalid_action": "無効な行動をしました(理由: {reason_text})",
    "bot_error": "ボットの内部エラーで待機に置き換えられました({error})",
    "match_end": "試合が終わりました(tick {ticks}、{winner_text})",
}
EVENT_TEXT = {
    "battlecats": {
        "spawn": "{unit_name}を召喚しました(ID {id})",
        "upgrade_income": "収入を上げました(収入 {income})",
        "hit": "{target_side}のユニットを攻撃 {count}回、合計 {damage} ダメージ",
        "base_hit": "{target_side}の基地を攻撃 {count}回、合計 {damage} ダメージ({target_side}の基地HP {hp})",
        "death": "{unit_name}が倒されました",
        **_COMMON_EVENT_TEXT,
    },
    "clash": {
        "build": "{building_name}を建てました(ID {id}、座標 x={x}, y={y})",
        "upgrade": "{building_name}(ID {id})を強化しました(レベル {level})",
        "train": "{unit_name}を訓練しました",
        "deploy": "{unit_name}を出撃させました(ID {id}、座標 x={x}, y={y})",
        "hit": "{target_side}の建物・ユニットを攻撃 {count}回、合計 {damage} ダメージ",
        "destroyed": "{target_side}の{building_name}(ID {id})を破壊しました",
        "death": "{unit_name}が倒されました",
        **_COMMON_EVENT_TEXT,
    },
}


def side_label(player, me):
    """陣営の呼び名: 自分なら「あなた」、そうでなければ「相手」。"""
    return "あなた" if player == me else "相手"


# 行動の成功を表す主イベント(行動名と同じ名前のイベント)
_MAIN_EVENTS = ("spawn", "upgrade_income", "build", "upgrade", "train", "deploy")


def _find_building(obs, building_id):
    for b in (obs or {}).get("my_buildings") or ():
        if b.get("id") == building_id:
            return b
    return None


def _event_fields(game, ev, me, obs=None):
    """イベントの項目に、テンプレートで使う派生値(日本語名・陣営名など)を足したもの。"""
    f = dict(ev)
    units = UNIT_NAMES.get(game, {})
    if "unit" in ev:
        f["unit_name"] = units.get(ev["unit"], str(ev["unit"]))
    if "building" in ev:
        f["building_name"] = BUILDING_NAMES.get(ev["building"], str(ev["building"]))
    elif ev.get("event") == "upgrade":
        b = _find_building(obs, ev.get("id"))
        f["building_name"] = BUILDING_NAMES.get(b.get("type"), "建物") if b else "建物"
    if "target_player" in ev:
        f["target_side"] = side_label(ev["target_player"], me)
    elif ev.get("event") == "destroyed" and "player" in ev:
        f["target_side"] = side_label(1 - ev["player"], me)
    if "target" in ev:
        f["target_name"] = units.get(ev["target"], str(ev["target"]))
    if "reason" in ev:
        f["reason_text"] = REASON_TEXT.get(ev["reason"], str(ev["reason"]))
    if ev.get("event") == "match_end":
        w = ev.get("winner")
        f["winner_text"] = "引き分け" if w is None else f"{side_label(w, me)}の勝ち"
    f.setdefault("count", 1)
    return f


def _format_event(game, ev, me, obs=None):
    tpl = EVENT_TEXT.get(game, {}).get(ev.get("event"))
    if tpl is None:
        return f"出来事: {ev.get('event')}"
    try:
        return tpl.format(**_event_fields(game, ev, me, obs))
    except (KeyError, IndexError, ValueError):
        return f"出来事: {ev.get('event')}"


def _get(d, *keys):
    """入れ子の辞書から値を取る。途中で欠けていれば None。"""
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _needed_money(game, action, obs, cat):
    name = action.get("action")
    if game == "battlecats":
        if name == "spawn":
            return _get(cat, "units", action.get("unit"), "cost")
        if name == "upgrade_income":
            return _get(cat, "upgrade_income", "cost")
    else:
        if name == "build":
            return _get(cat, "buildings", action.get("building"), "cost")
        if name == "train":
            return _get(cat, "units", action.get("unit"), "train_cost")
        if name == "upgrade":
            b = _find_building(obs, action.get("building_id"))
            per = _get(cat, "upgrade", "cost_per_level")
            if b is not None and isinstance(b.get("level"), int) and per is not None:
                return b["level"] * per
    return None


def _reason_detail(game, reason, action, obs, cat, money):
    """無効理由の補足(値が得られなければ空文字)。"""
    action = action if isinstance(action, dict) else {}
    vals = None
    if reason == "insufficient_money":
        need = _needed_money(game, action, obs, cat)
        if need is not None and money is not None:
            vals = {"need": need, "have": money}
    elif reason == "unit_limit":
        limit = _get(cat, "unit_limit")
        vals = None if limit is None else {"limit": limit}
    elif reason == "income_cap":
        cap = _get(cat, "upgrade_income", "cap")
        vals = None if cap is None else {"cap": cap}
    elif reason == "max_level":
        mx = _get(cat, "upgrade", "max_level")
        vals = None if mx is None else {"max_level": mx}
    elif reason == "out_of_bounds":
        w, h = _get(cat, "map", "width"), _get(cat, "map", "height")
        if w is None or h is None:
            return ""
        board = {"width": w, "height": h, "xmax": w - 1, "ymax": h - 1}
        ranges = _get(cat, "build_x_range")
        player = (obs or {}).get("player")
        if action.get("action") == "build" and ranges and player in (0, 1):
            x0, x1 = ranges[player]
            return REASON_DETAIL["out_of_bounds"].format(x0=x0, x1=x1, **board)
        return BOARD_DETAIL.format(**board)
    if vals is None:
        return ""
    return REASON_DETAIL[reason].format(**vals)


def describe_invalid(game, reason, action, obs, cat, money):
    """エンジンが無効と判定した行動の説明。役立つ値(必要額と所持額、上限、範囲)が得られれば含める。"""
    name = action.get("action") if isinstance(action, dict) else None
    verb = ACTION_TEXT.get(game, {}).get(name)
    head = f"{verb}できませんでした" if verb else "行動は無効でした"
    text = REASON_TEXT.get(reason, f"無効な行動です({reason})")
    return f"{head}: {text}{_reason_detail(game, reason, action, obs, cat, money)}"


def describe_result(game, result, obs, cat):
    """自分の行動の結果の文章。成功なら何が起きたかと「資金 a→b」、無効なら理由、待機なら「待機しました」。"""
    action = result.get("action") or {}
    if not result.get("valid"):
        return describe_invalid(game, result.get("reason"), action, obs, cat, result.get("money_before"))
    name = action.get("action")
    if name == "wait":
        return "待機しました"
    me = result.get("player", (obs or {}).get("player"))
    main = next((ev for ev in result.get("events") or () if ev.get("event") == name and name in _MAIN_EVENTS), None)
    if main is not None:
        what = _format_event(game, main, me, obs)
    else:
        what = f"{ACTION_TEXT.get(game, {}).get(name, name)}しました"
    return f"{what}。資金 {result.get('money_before')}→{result.get('money_after')}"


NO_EVENTS = "(前回の判断から、出来事はありません)"
_AGGREGATED = ("hit", "base_hit")


def summarize_events(game, events, me):
    """イベントを陣営(あなた/相手)ごとにまとめた要約の行。

    hit / base_hit は件数と合計ダメージ(base_hit は最後の基地HPも)にまとめ、
    それ以外は同じ文の繰り返しを「×n」にまとめる。並びは最初に起きた順。
    """
    groups = {}  # key -> [prefix, fields or text, count]
    for ev in events:
        kind = ev.get("event")
        prefix = f"{side_label(ev['player'], me)}: " if "player" in ev else ""
        if kind in _AGGREGATED:
            key = (prefix, kind, ev.get("target_player"))
            g = groups.get(key)
            if g is None:
                groups[key] = [prefix, _event_fields(game, ev, me), 1]
            else:
                g[1]["damage"] = g[1].get("damage", 0) + ev.get("damage", 0)
                if "hp" in ev:
                    g[1]["hp"] = ev["hp"]
                g[2] += 1
        else:
            text = _format_event(game, ev, me)
            key = (prefix, text)
            if key in groups:
                groups[key][2] += 1
            else:
                groups[key] = [prefix, text, 1]
    if not groups:
        return [NO_EVENTS]
    lines = []
    for prefix, body, count in groups.values():
        if isinstance(body, dict):
            body["count"] = count
            text = EVENT_TEXT[game][body["event"]].format(**body)
        else:
            text = body + (f" ×{count}" if count > 1 else "")
        lines.append(prefix + text)
    return lines


def _pair(values, me, fmt="{}"):
    """[先手の値, 後手の値] を「あなた x / 相手 y」にする。"""
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        return "不明"
    return f"あなた {fmt.format(values[me])} / 相手 {fmt.format(values[1 - me])}"


def describe_summary(game, summary, me, stopped_by):
    """試合結果の行(人間の陣営 me から見た勝敗と、エンジンの集計)。投了で打ち切った場合はその旨も含む。"""
    lines = []
    if stopped_by is not None:
        who = "あなた" if stopped_by == me else "相手"
        lines.append(f"{who}が投了したため、試合を打ち切りました(打ち切った時点の集計)")
    w = summary.get("winner")
    verdict = "引き分け" if w is None else ("あなたの勝ち" if w == me else "あなたの負け")
    lines.append(f"結果: {verdict}(終了 tick {summary.get('ticks')})")
    if game == "clash":
        lines.append("建物の破壊率(壊された割合): " + _pair(summary.get("destruction_pct"), me, "{}%"))
    else:
        lines.append("基地HP: " + _pair(summary.get("base_hp"), me))
    lines.append("資金: " + _pair(summary.get("money"), me, "{}円"))
    lines.append("与ダメージ: " + _pair(summary.get("damage_dealt"), me))
    lines.append(f"行動数 {summary.get('action_count')}(両陣営の合計)、うち無効 {summary.get('invalid_actions')}")
    return lines
