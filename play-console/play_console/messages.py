"""日本語のメッセージカタログと、行動結果・イベント・試合結果・ヘルプの文章化。

カタログのキーは契約(arena_interface.validate の UNITS・BUILDINGS・ACTIONS・INVALID_REASONS・
EVENTS・COMMON_EVENTS)の語彙と1対1に対応する(網羅はテストで確かめる)。
文章に埋め込む値は、エンジンが渡したもの(観測・行動結果・イベント・サマリー・カタログ)だけから得る。
"""

UNIT_NAMES = {
    "battlecats": {"swordsman": "剣士", "shield": "盾兵", "archer": "弓兵"},
    "clash": {"soldier": "兵士", "archer": "弓兵"},
}

BUILDING_NAMES = {"town_hall": "タウンホール", "tower": "防衛塔", "mine": "鉱山", "wall": "壁", "barracks": "兵舎"}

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
    "spawn_cooldown": "召喚の待ち時間(クールタイム)中です",
    "no_barracks": "兵舎がありません",
    "building_limit": "この建物は今のタウンホールのレベルではこれ以上建てられません",
}

# 無効理由の補足(値が得られたときだけ REASON_TEXT の後ろに足す。str.format の名前つき引数)
REASON_DETAIL = {
    "insufficient_money": "(必要 {need}円、所持 {have}円)",
    "unit_limit": "(上限 {limit}体)",
    "income_cap": "(上限 {cap})",
    "out_of_bounds": "(建設できる範囲は x={x0}〜{x1}、y=0〜{ymax}。盤面は 幅{width}×高さ{height})",
    "max_level": "(最大レベル {max_level})",
    "spawn_cooldown": "(あと {remaining} tick)",
    "building_limit": "(上限 {limit})",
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


def _event_fields(game, ev, me, obs=None, stopped_by=None):
    """イベントの項目に、テンプレートで使う派生値(日本語名・陣営名など)を足したもの。

    stopped_by が与えられた(投了で打ち切った)場合、match_end は勝敗ではなく誰が投了したかを表す。
    """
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
        if stopped_by is not None:
            f["winner_text"] = f"{side_label(stopped_by, me)}が投了"
        else:
            f["winner_text"] = "引き分け" if w is None else f"{side_label(w, me)}の勝ち"
    f.setdefault("count", 1)
    return f


def _format_event(game, ev, me, obs=None, stopped_by=None):
    tpl = EVENT_TEXT.get(game, {}).get(ev.get("event"))
    if tpl is None:
        return f"出来事: {ev.get('event')}"
    try:
        return tpl.format(**_event_fields(game, ev, me, obs, stopped_by))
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
            if b is None or not _is_int(b.get("level")):
                return None
            per = _get(cat, "upgrade", "cost_per_level")
            if per is not None:
                return b["level"] * per
            return _level_value(_levels(cat, b.get("type")), b["level"], "upgrade_cost")
    return None


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _levels(cat, kind):
    """カタログの建物のレベルごとの値(タウンホールは town_hall.levels)。無ければ None。"""
    levels = _get(cat, "town_hall", "levels") if kind == "town_hall" else _get(cat, "buildings", kind, "levels")
    return levels if isinstance(levels, list) else None


def _level_value(levels, level, key):
    """レベル(1始まり)の値。範囲外・欠けていれば None。"""
    if not levels or not _is_int(level) or not 1 <= level <= len(levels):
        return None
    value = _get(levels[level - 1], key)
    return value if _is_int(value) else None


def _hall_level(obs):
    hall = next((b for b in (obs or {}).get("my_buildings") or () if isinstance(b, dict)
                 and b.get("type") == "town_hall"), None)
    return hall.get("level") if hall else None


def _building_limit(kind, obs, cat):
    """自分のタウンホールのレベルでの建物数の上限(カタログの town_hall.levels[].limits と観測から)。分からなければ None。"""
    limits = _limits(obs, cat)
    limit = (limits or {}).get(kind)
    return limit if _is_int(limit) else None


def _limits(obs, cat):
    """自分のタウンホールのレベルでの建物数の上限の表(分からなければ None)。"""
    levels, level = _levels(cat, "town_hall"), _hall_level(obs)
    if not levels or not _is_int(level) or not 1 <= level <= len(levels):
        return None
    limits = _get(levels[level - 1], "limits")
    return limits if isinstance(limits, dict) else None


def _unit_limit(obs, cat):
    """ユニット数の上限: カタログの unit_limit、無ければタウンホールのレベルの army_cap。分からなければ None。"""
    limit = _get(cat, "unit_limit")
    if limit is not None:
        return limit
    return _level_value(_levels(cat, "town_hall"), _hall_level(obs), "army_cap")


def _reason_detail(game, reason, action, obs, cat, money):
    """無効理由の補足(値が得られなければ空文字)。"""
    action = action if isinstance(action, dict) else {}
    vals = None
    if reason == "insufficient_money":
        need = _needed_money(game, action, obs, cat)
        if need is not None and money is not None:
            vals = {"need": need, "have": money}
    elif reason == "unit_limit":
        limit = _unit_limit(obs, cat)
        vals = None if limit is None else {"limit": limit}
    elif reason == "income_cap":
        cap = _get(cat, "upgrade_income", "cap")
        vals = None if cap is None else {"cap": cap}
    elif reason == "spawn_cooldown":  # 観測の spawn_cooldowns(省略可能)から残りが分かるときだけ
        cds = (obs or {}).get("spawn_cooldowns")
        left = cds.get(action.get("unit")) if isinstance(cds, dict) else None
        ok = isinstance(left, int) and not isinstance(left, bool) and left > 0
        vals = {"remaining": left} if ok else None
    elif reason == "building_limit" and action.get("action") == "build":
        limit = _building_limit(action.get("building"), obs, cat)
        vals = None if limit is None else {"limit": limit}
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


def summarize_events(game, events, me, stopped_by=None):
    """イベントを陣営(あなた/相手)ごとにまとめた要約の行。

    hit / base_hit は件数と合計ダメージ(base_hit は最後の基地HPも)にまとめ、
    それ以外は同じ文の繰り返しを「×n」にまとめる。並びは最初に起きた順。
    stopped_by(投了した陣営)が与えられれば、試合の終了は投了として表す。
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
            text = _format_event(game, ev, me, stopped_by=stopped_by)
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


_META_HELP = [
    "  help(h, ?)  このヘルプを表示(判断は消費しません)",
    "  status(s)   盤面と状態を再表示(判断は消費しません)",
    "  quit(q)     投了(確認のあと試合を打ち切ります)",
    "  番号でも選べます。引数を省くと1つずつ入力を促します(空行で取り消し)",
    "  ユニット・建物は英語名・日本語名のどちらでも入力できます",
]


def _cmd(command, label):
    return f"  {command:<26} {label}"


def _has_combat(units):
    """カタログのユニットに攻撃間隔と射程がある(本物のルール)か。"""
    return bool(units) and all(isinstance(v, dict) and "attack_interval" in v and "range" in v
                               for v in units.values())


def _has_cooldown(units):
    return any(isinstance(v, dict) and "spawn_cooldown" in v for v in units.values())


def _battlecats_mock_rules(cat, units):
    """モックのルール(ユニット同士は戦わず、基地に着いたら一定間隔で攻撃)。"""
    return [
        f"  ユニットはレーン(長さ {cat.get('lane_length')})を相手の基地へ進み、"
        f"着いたら {cat.get('base_attack_every')}tickごとに基地を攻撃します",
        "  ユニット同士は戦いません。相手の基地HPを0にすれば勝ち。"
        f"最大tick({cat.get('max_ticks')})で終われば基地HPの多い方の勝ち",
        "  ユニットの性能: " + "、".join(
            f"{name} HP{_get(units, u, 'hp')} 速さ{_get(units, u, 'speed')} 攻撃{_get(units, u, 'base_damage')}"
            for u, name in UNIT_NAMES["battlecats"].items()),
    ]


def _unit_spec_real(units, u, name):
    text = (f"{name} HP{_get(units, u, 'hp')} 速さ{_get(units, u, 'speed')} 攻撃{_get(units, u, 'attack')}"
            f" 射程{_get(units, u, 'range')} 攻撃間隔{_get(units, u, 'attack_interval')}")
    cd = _get(units, u, "spawn_cooldown")
    return text if cd is None else f"{text} 召喚の待ち時間{cd}tick"


def _battlecats_real_rules(cat, units):
    """本物のルール(射程内の敵ユニット・基地を攻撃。値はカタログから)。"""
    lines = [
        f"  ユニットはレーン(長さ {cat.get('lane_length')})を相手の基地へ進みます。"
        "射程内の敵ユニットを攻撃し、敵がいなければ前進、相手の基地が射程に入れば基地を攻撃(攻撃間隔はユニットごと)",
        "  相手の基地HPを0にすれば勝ち。"
        f"最大tick({cat.get('max_ticks')})で終われば基地HPの多い方の勝ち",
    ]
    if _has_cooldown(units):
        lines.append("  召喚すると、同じ種類はユニットごとの待ち時間(tick)が過ぎるまで召喚できません")
    lines.append("  ユニットの性能: " + "、".join(
        _unit_spec_real(units, u, name) for u, name in UNIT_NAMES["battlecats"].items()))
    return lines


def _battlecats_help(cat):
    units, up = cat.get("units", {}), cat.get("upgrade_income", {})
    lines = ["[操作一覧](コマンド  説明(コスト))"]
    for u, name in UNIT_NAMES["battlecats"].items():
        lines.append(_cmd(f"spawn {u}", f"{name}を召喚({_get(units, u, 'cost')}円)"))
    lines.append(_cmd("upgrade", f"収入アップ({up.get('cost')}円、収入 +{up.get('step')}、上限 {up.get('cap')})"))
    lines.append(_cmd("wait", "待機"))
    lines += _META_HELP
    lines += [
        "[無効になる条件]",
        f"  {REASON_TEXT['insufficient_money']}: 資金がコストより少ないとき",
        f"  {REASON_TEXT['unit_limit']}: 自分のユニットが {cat.get('unit_limit')}体いるとき",
        f"  {REASON_TEXT['income_cap']}: 収入がすでに {up.get('cap')} のとき",
        f"  {REASON_TEXT['unknown_unit']}: 召喚するユニットの種類が正しくないとき",
    ]
    real = _has_combat(units)
    if real and _has_cooldown(units):
        lines.append(f"  {REASON_TEXT['spawn_cooldown']}: 同じ種類を前に召喚してから、待ち時間が過ぎていないとき")
    lines += [
        "[ルールの要点]",
        f"  {cat.get('income_every')}tickごとに収入ぶん資金が増えます(収入による増加は {cat.get('money_cap')}円まで)",
    ]
    lines += _battlecats_real_rules(cat, units) if real else _battlecats_mock_rules(cat, units)
    lines += [
        "[盤面の見方]",
        "  左端が先手基地、右端が後手基地。大文字=あなた、小文字=相手",
        "  S=剣士 D=盾兵 A=弓兵 *=同じ列に2体以上 .=空き",
    ]
    return lines


def buildable(blds):
    """建設の一覧に載せる建物: 契約の BUILDABLE の順で、カタログに載っているもの(モックに兵舎は無い)。"""
    from arena_interface.validate import BUILDABLE
    return [b for b in BUILDABLE if b in blds]


def has_levels(cat):
    """カタログの建物にレベルごとの値がある(本物のルール)か。"""
    blds = (cat or {}).get("buildings") or {}
    return bool(blds) and all(isinstance(v, dict) and isinstance(v.get("levels"), list) for v in blds.values())


def _v(value):
    return "?" if value is None else value


def upgrade_label(cat):
    """操作一覧の強化の説明。本物は建物ごとの費用(ヘルプに一覧)、モックは「円×現在のレベル」。"""
    up = cat.get("upgrade", {})
    if has_levels(cat):
        return f"建物を強化(費用は建物とレベルごと。help で一覧、最大レベル {_v(up.get('max_level'))})"
    return f"建物を強化({_v(up.get('cost_per_level'))}円×現在のレベル、最大レベル {_v(up.get('max_level'))})"


def train_label(cat, unit, name):
    """操作一覧の訓練の説明。カタログに訓練時間があれば添える。"""
    cost = _v(_get(cat, "units", unit, "train_cost"))
    time = _get(cat, "units", unit, "train_time")
    return f"{name}を訓練({cost}円)" if time is None else f"{name}を訓練({cost}円、訓練 {time}tick)"


def _per_level(cat, kind, key):
    """建物のレベルごとの値を「a/b/c」にする(値の無いレベルは載せない)。"""
    vals = [lv.get(key) for lv in _levels(cat, kind) or () if isinstance(lv, dict)]
    return "/".join(str(v) for v in vals if _is_int(v))


def _upgrade_costs(cat):
    """建物ごとの強化費用(レベル1→2/2→3…)の文。最大レベルの値(None)は載せない。"""
    parts = []
    for kind in (*buildable(cat.get("buildings") or {}), "town_hall"):
        costs = _per_level(cat, kind, "upgrade_cost")
        if costs:
            parts.append(f"{BUILDING_NAMES[kind]} {costs}")
    return "、".join(parts)


def _limits_text(limits):
    return " ".join(f"{BUILDING_NAMES[b]}{limits[b]}" for b in buildable(limits))


def _clash_range(ranges, player):
    if player in (0, 1) and len(ranges) == 2:
        x0, x1 = ranges[player]
        return f"x={x0}〜{x1}"
    return "、".join(f"{label} x={r[0]}〜{r[1]}" for label, r in zip(("先手", "後手"), ranges))


def _clash_real_reasons(cat, obs, build_range):
    """本物のルールの無効になる条件(値はカタログと観測から)。"""
    mp = cat.get("map", {})
    deploy = cat.get("deploy_x_range") or []
    if deploy:
        where = f"自陣の出撃範囲({_clash_range(deploy, (obs or {}).get('player'))})"
    else:
        where = f"盤面(幅{mp.get('width')}×高さ{mp.get('height')})"
    limits, level, unit_limit = _limits(obs, cat), _hall_level(obs), _unit_limit(obs, cat)
    return [
        f"  {REASON_TEXT['insufficient_money']}: 資金がコストより少ないとき",
        f"  {REASON_TEXT['out_of_bounds']}: 建設は自陣({build_range}、y=0〜{mp.get('height', 0) - 1})の外、"
        f"出撃は{where}の外のとき",
        f"  {REASON_TEXT['occupied']}: 建物や地形(#)のあるマスに建てた・出撃させたとき",
        f"  {REASON_TEXT['building_limit']}: その種類の建物が上限まであるとき"
        + (f"(タウンホールのレベル{level}では {_limits_text(limits)})" if limits else ""),
        f"  {REASON_TEXT['max_level']}: レベル {_get(cat, 'upgrade', 'max_level')} の建物を強化したとき",
        f"  {REASON_TEXT['not_found']}: 強化する建物のIDが自分の建物に無いとき",
        f"  {REASON_TEXT['no_barracks']}: 兵舎が1つも無いのに訓練したとき",
        f"  {REASON_TEXT['unit_limit']}: 出撃中・訓練済み・訓練中のユニットの合計が上限"
        + (f"({unit_limit}体)" if unit_limit is not None else "") + "のとき",
        f"  {REASON_TEXT['no_trained_unit']}: その種類の訓練済みのユニットが0体で出撃したとき",
    ]


def _clash_real_rules(cat):
    """本物のルールの要点(値はカタログから)。"""
    units = cat.get("units", {})
    times = "、".join(f"{name} {_get(units, u, 'train_time')}tick" for u, name in UNIT_NAMES["clash"].items())
    specs = "、".join(
        f"{name} HP{_get(units, u, 'hp')} 攻撃{_get(units, u, 'attack')} 射程{_get(units, u, 'range')}"
        f" 攻撃間隔{_get(units, u, 'attack_interval')} 移動間隔{_get(units, u, 'move_every')}"
        for u, name in UNIT_NAMES["clash"].items())
    return [
        f"  {cat.get('income_every')}tickごとに収入ぶん資金が増えます(上限はタウンホールのレベルごとに "
        f"{_per_level(cat, 'town_hall', 'money_cap')}円)。鉱山1つで収入 +{_per_level(cat, 'mine', 'income')}"
        "(レベルごと)",
        f"  兵舎で訓練すると、訓練時間({times})のあと訓練済みになります。兵舎のレベルで同時に訓練できる数が増えます",
        "  出撃させたユニットは目標の建物へ道を進みます。兵士は防衛塔を優先し、弓兵は最も近い建物を狙います。"
        "壁は壊して進むか回り込みます",
        "  ユニット同士も戦います(射程内の敵ユニットを優先して攻撃)",
        f"  防衛塔は射程 {_get(cat, 'tower', 'range')} の敵ユニットを {_get(cat, 'tower', 'every')}tickごとに攻撃します"
        f"(攻撃力はレベルごとに {_per_level(cat, 'tower', 'attack')})",
        f"  強化費用(レベル1→2/2→3): {_upgrade_costs(cat)}。強化すると建物のHPなどが上がります",
        f"  相手のタウンホールを壊せば勝ち。最大tick({cat.get('max_ticks')})で終われば"
        "相手の建物の破壊率(壁を除く)が高い方の勝ち",
        f"  ユニットの性能: {specs}",
    ]


def _clash_mock_rules(cat, mp, up, build_range):
    """モックのルールの無効になる条件と要点(従来の文)。"""
    return [
        f"  {REASON_TEXT['insufficient_money']}: 資金がコストより少ないとき",
        f"  {REASON_TEXT['out_of_bounds']}: 建設は自陣({build_range}、y=0〜{mp.get('height', 0) - 1})の外、"
        f"出撃は盤面(幅{mp.get('width')}×高さ{mp.get('height')})の外のとき",
        f"  {REASON_TEXT['occupied']}: 建物のあるマスに建てたとき",
        f"  {REASON_TEXT['max_level']}: レベル {up.get('max_level')} の建物を強化したとき",
        f"  {REASON_TEXT['not_found']}: 強化する建物のIDが自分の建物に無いとき",
        f"  {REASON_TEXT['no_trained_unit']}: 訓練済みのユニットが0体で出撃したとき",
        "[ルールの要点]",
        f"  {cat.get('income_every')}tickごとに収入ぶん資金が増えます(上限 {cat.get('money_cap')}円)。"
        f"鉱山1つで収入 +{cat.get('mine_income')}",
        "  訓練したユニットを出撃させると、最寄りの敵の建物へ進んで攻撃します。ユニット同士は戦いません",
        f"  防衛塔は射程 {_get(cat, 'tower', 'range')} の敵ユニットを {_get(cat, 'tower', 'every')}tickごとに攻撃します",
        f"  強化すると建物のHPが +{up.get('hp_gain')}。相手のタウンホールを壊せば勝ち。"
        f"最大tick({cat.get('max_ticks')})で終われば相手の建物を多く壊した方の勝ち",
    ]


def _clash_help(cat, obs):
    blds, up = cat.get("buildings", {}), cat.get("upgrade", {})
    mp = cat.get("map", {})
    real = has_levels(cat)
    build_range = _clash_range(cat.get("build_x_range") or [], (obs or {}).get("player"))
    lines = ["[操作一覧](コマンド  説明(コスト))"]
    for b in buildable(blds):
        lines.append(_cmd(f"build {b} <x> <y>", f"{BUILDING_NAMES[b]}を建設({_get(blds, b, 'cost')}円)"))
    if real:
        lines.append(_cmd("upgrade <建物ID>", f"建物を強化(費用は建物とレベルごと、最大レベル {up.get('max_level')})"))
    else:
        lines.append(_cmd("upgrade <建物ID>", f"建物を強化({up.get('cost_per_level')}円×現在のレベル、"
                                             f"最大レベル {up.get('max_level')})"))
    for u, name in UNIT_NAMES["clash"].items():
        lines.append(_cmd(f"train {u}", train_label(cat, u, name)))
    for u, name in UNIT_NAMES["clash"].items():
        lines.append(_cmd(f"deploy {u} <x> <y>", f"{name}を出撃(訓練済みのユニットを1体使う)"))
    lines.append(_cmd("wait", "待機"))
    lines += _META_HELP
    lines.append("[無効になる条件]")
    if real:
        lines += _clash_real_reasons(cat, obs, build_range)
        lines.append("[ルールの要点]")
        lines += _clash_real_rules(cat)
    else:
        lines += _clash_mock_rules(cat, mp, up, build_range)
    lines += [
        "[盤面の見方]",
        "  上の目盛りが x(十の位・一の位)、左の目盛りが y。大文字=あなた、小文字=相手",
        f"  H=タウンホール T=防衛塔 M=鉱山 W=壁{' B=兵舎' if 'barracks' in blds else ''} S=兵士 A=弓兵 *=重なり"
        f"{' #=地形(通れず建てられない)' if 'obstacles' in cat else ''}",
        "  .=あなたが建設できる空きマス ,=それ以外の空きマス",
    ]
    return lines


def help_text(game, cat, obs=None):
    """ゲームのヘルプ: 操作一覧(コマンド・引数・コスト)、無効になる条件、ルールの要点、盤面の見方。

    コストや範囲はカタログ(と、あれば観測の陣営)から作る。
    """
    lines = _clash_help(cat, obs) if game == "clash" else _battlecats_help(cat)
    return "\n".join(lines)
