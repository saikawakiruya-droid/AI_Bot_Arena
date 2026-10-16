"""契約(観測・行動・イベント・状態・サマリー・リプレイ・ルールボット)の検証。

各 validate_* は、エラー文字列のリストを返す(空なら適合)。assert_valid で例外化できる。
形式のみを見る。資金などのゲーム状態に依存する検証(有効/無効の判定)はエンジンの責務。
"""
from . import SCHEMA_VERSION  # noqa: F401  (公開名として残す)
from .version import check_schema_version, parse_version

METRICS_SINCE = (0, 2)  # サマリーの追加指標を確かめる版。0.1 以前のサマリーでは従来どおり未知の項目として無視する

GAMES = ("battlecats", "clash")
UNITS = {
    "battlecats": ("swordsman", "shield", "archer"),
    "clash": ("soldier", "archer"),
}
BUILDINGS = ("town_hall", "tower", "mine", "wall", "barracks")  # barracks は 0.3 で追加(兵舎)
BUILDABLE = ("tower", "mine", "wall", "barracks")
ACTIONS = {
    "battlecats": ("spawn", "upgrade_income", "wait"),
    "clash": ("build", "upgrade", "train", "deploy", "wait"),
}
INVALID_REASONS = (
    "unknown_action", "unknown_unit", "unknown_building", "bad_params",
    "insufficient_money", "unit_limit", "income_cap", "out_of_bounds",
    "occupied", "max_level", "no_trained_unit", "not_found",
    "spawn_cooldown",  # 0.2 で追加(召喚クールタイム中)
    "no_barracks", "building_limit",  # 0.3 で追加(兵舎が無い・建物数の上限)
)
# サマリーの省略可能な追加指標(0.2)
END_REASONS = ("base_destroyed", "max_ticks", "stopped", "aborted")  # 終わり方 end_reason
SUMMARY_PAIR_INTS = ("base_damage_dealt", "unit_damage_dealt", "money_earned", "money_spent",
                     "units_spawned", "units_lost", "kills",
                     "buildings_destroyed")  # 陣営ごとの [int >= 0, int >= 0]。buildings_destroyed は 0.3 で追加
UNIT_STAT_KEYS = ("spawned", "lost", "kills", "damage_dealt", "damage_taken")  # unit_stats の各種類の項目
EVENTS = {
    "battlecats": {
        "spawn": ("player", "unit", "id"),
        "upgrade_income": ("player", "income"),
        "hit": ("player", "target_player", "unit", "target", "damage"),
        "base_hit": ("player", "target_player", "damage", "hp"),
        "death": ("player", "unit"),
    },
    "clash": {
        "build": ("player", "building", "id", "x", "y"),
        "upgrade": ("player", "id", "level"),
        "train": ("player", "unit"),
        "deploy": ("player", "unit", "id", "x", "y"),
        "hit": ("player", "target_player", "damage", "target_id"),
        "destroyed": ("player", "building", "id"),
        "death": ("player", "unit"),
    },
}
COMMON_EVENTS = {
    "invalid_action": ("player", "reason"),
    "bot_error": ("player", "error"),
    "match_end": ("winner", "ticks"),
}
RULE_VARS = ("money", "income", "tick", "my_base_hp", "enemy_base_hp", "my_unit_count", "enemy_count")
RULE_OPS = (">=", ">", "<=", "<", "==", "!=")
NOTE_MAX_LEN = 1000  # 観測の operator_notes の本文の最大文字数


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def assert_valid(errors):
    if errors:
        raise ValueError("; ".join(errors))


def _need(d, keys, errs, where):
    for k in keys:
        if k not in d:
            errs.append(f"{where}: missing '{k}'")


def validate_observation(obs, game="battlecats"):
    errs = []
    if not isinstance(obs, dict):
        return ["observation: not an object"]
    _need(obs, ("tick", "player", "money", "income", "my_base_hp", "enemy_base_hp",
                "my_units", "enemy_units", "available_actions"), errs, "observation")
    if errs:
        return errs
    if obs.get("game", game) != game:
        errs.append(f"observation: game must be '{game}'")
    if not _int(obs["tick"]) or obs["tick"] < 0:
        errs.append("observation: tick must be int >= 0")
    if obs["player"] not in (0, 1):
        errs.append("observation: player must be 0 or 1")
    for k in ("money", "income", "my_base_hp", "enemy_base_hp"):
        if not _int(obs[k]):
            errs.append(f"observation: {k} must be int")
    for side in ("my_units", "enemy_units"):
        if not isinstance(obs[side], list):
            errs.append(f"observation: {side} must be list")
            continue
        for u in obs[side]:
            if not isinstance(u, dict) or u.get("type") not in UNITS[game] or not _int(u.get("id")) or not _int(u.get("hp")):
                errs.append(f"observation: bad unit in {side}: {u}")
            elif game == "battlecats" and not _num(u.get("position")):
                errs.append(f"observation: unit needs numeric position: {u}")
            elif game == "clash" and not (_int(u.get("x")) and _int(u.get("y"))):
                errs.append(f"observation: unit needs int x,y: {u}")
    if not isinstance(obs["available_actions"], list) or any(a not in ACTIONS[game] for a in obs["available_actions"]):
        errs.append("observation: available_actions must be subset of " + str(ACTIONS[game]))
    if game == "clash":
        _need(obs, ("map", "my_buildings", "enemy_buildings", "trained"), errs, "observation")
        if not errs:
            m = obs["map"]
            if not (isinstance(m, dict) and _int(m.get("width")) and _int(m.get("height"))):
                errs.append("observation: map needs int width,height")
            elif "obstacles" in m:  # 省略可能な追加項目(0.3)
                errs += validate_obstacles(m["obstacles"])
            for side in ("my_buildings", "enemy_buildings"):
                for b in obs[side]:
                    if not (isinstance(b, dict) and b.get("type") in BUILDINGS and all(_int(b.get(k)) for k in ("id", "x", "y", "hp", "level"))):
                        errs.append(f"observation: bad building in {side}: {b}")
        if "trained_units" in obs:  # 省略可能な追加項目(0.3)
            errs += validate_trained_units(obs["trained_units"], game)
        if "training" in obs:  # 省略可能な追加項目(0.3)
            errs += validate_training(obs["training"], game)
    if "operator_notes" in obs:  # 省略可能な追加項目(後方互換)。あるときだけ形を確かめる
        errs += validate_operator_notes(obs["operator_notes"])
    if "spawn_cooldowns" in obs:  # 省略可能な追加項目(後方互換)
        errs += validate_spawn_cooldowns(obs["spawn_cooldowns"], game)
    return errs


def validate_operator_notes(notes):
    """観測の省略可能な追加項目 operator_notes: [{"tick": int >= 0, "text": str(1〜1000 文字)}]"""
    if not isinstance(notes, list):
        return ["observation: operator_notes must be list"]
    errs = []
    for n in notes:
        if not (isinstance(n, dict) and _int(n.get("tick")) and n["tick"] >= 0
                and isinstance(n.get("text"), str) and 1 <= len(n["text"]) <= NOTE_MAX_LEN):
            errs.append(f"observation: bad operator note {n!r} (needs tick int >= 0, text 1-{NOTE_MAX_LEN} chars)")
    return errs


def validate_spawn_cooldowns(value, game="battlecats"):
    """観測の省略可能な追加項目 spawn_cooldowns: {ユニットの種類(UNITS[game]): 残りtick(int >= 0)}"""
    if not isinstance(value, dict):
        return ["observation: spawn_cooldowns must be an object"]
    errs = []
    for k, n in value.items():
        if k not in UNITS[game]:
            errs.append(f"observation: spawn_cooldowns key {k!r} not in {UNITS[game]}")
        elif not (_int(n) and n >= 0):
            errs.append(f"observation: spawn_cooldowns[{k!r}] must be int >= 0")
    return errs


def validate_trained_units(value, game="clash"):
    """観測の省略可能な追加項目 trained_units: {ユニットの種類(UNITS[game]): 訓練済みの数(int >= 0)}"""
    if not isinstance(value, dict):
        return ["observation: trained_units must be an object"]
    errs = []
    for k, n in value.items():
        if k not in UNITS[game]:
            errs.append(f"observation: trained_units key {k!r} not in {UNITS[game]}")
        elif not _nonneg_int(n):
            errs.append(f"observation: trained_units[{k!r}] must be int >= 0")
    return errs


def validate_training(value, game="clash"):
    """観測の省略可能な追加項目 training: [{"unit": UNITS[game], "remaining": 残りtick(int >= 0)}](訓練中の列)"""
    if not isinstance(value, list):
        return ["observation: training must be list"]
    return [f"observation: bad training entry {e!r} (needs unit in {UNITS[game]}, remaining int >= 0)"
            for e in value
            if not (isinstance(e, dict) and e.get("unit") in UNITS[game] and _nonneg_int(e.get("remaining")))]


def validate_obstacles(value):
    """観測の map の省略可能な追加項目 obstacles: [[x, y], ...](地形のマス。x, y は int)"""
    if not isinstance(value, list):
        return ["observation: map.obstacles must be list"]
    return [f"observation: bad obstacle {c!r} (needs [int x, int y])"
            for c in value if not (isinstance(c, list) and len(c) == 2 and all(_int(e) for e in c))]


def _nonneg_int(x):
    return _int(x) and x >= 0


def _per_player_dicts(sm, key, keys, check, errs, what):
    """[陣営0の辞書, 陣営1の辞書]。キーは keys のいずれか、値は check を満たす。"""
    x = sm[key]
    if not (isinstance(x, list) and len(x) == 2 and all(isinstance(d, dict) for d in x)):
        errs.append(f"summary: {key} must be [object, object]")
        return
    for p, d in enumerate(x):
        for k, val in d.items():
            if k not in keys:
                errs.append(f"summary: {key}[{p}] key {k!r} not in {keys}")
            elif not check(val):
                errs.append(f"summary: {key}[{p}][{k!r}] must be {what}")


def validate_summary_metrics(sm, game="battlecats"):
    """サマリーの省略可能な追加指標。あるキーだけ形を確かめる(無ければ [])。"""
    if not isinstance(sm, dict):
        return ["summary: not an object"]
    errs = []
    for k in SUMMARY_PAIR_INTS:
        if k in sm and not (isinstance(sm[k], list) and len(sm[k]) == 2 and all(_nonneg_int(e) for e in sm[k])):
            errs.append(f"summary: {k} must be [int >= 0, int >= 0]")
    if "resource_efficiency" in sm:
        x = sm["resource_efficiency"]
        if not (_pair(x) and all(e >= 0 for e in x)):
            errs.append("summary: resource_efficiency must be [number >= 0, number >= 0]")
    if "invalid_reasons" in sm:
        _per_player_dicts(sm, "invalid_reasons", INVALID_REASONS, _nonneg_int, errs, "int >= 0")
    if "unit_stats" in sm:
        def stat(s):
            return isinstance(s, dict) and all(k in s and _nonneg_int(s[k]) for k in UNIT_STAT_KEYS)
        _per_player_dicts(sm, "unit_stats", UNITS[game], stat, errs,
                          f"an object with int >= 0 {UNIT_STAT_KEYS}")
    if "end_reason" in sm and (not isinstance(sm["end_reason"], str) or sm["end_reason"] not in END_REASONS):
        errs.append(f"summary: end_reason {sm['end_reason']!r} not in {END_REASONS}")
    return errs


def validate_cause(cause):
    """イベントの省略可能な追加項目 cause: {"action_seq": int >= 0 | None, "unit_id"?: int, "building_id"?: int}"""
    if not isinstance(cause, dict):
        return ["event cause: not an object"]
    errs = []
    if "action_seq" not in cause:
        errs.append("event cause: missing 'action_seq'")
    else:
        seq = cause["action_seq"]
        if seq is not None and not (_int(seq) and seq >= 0):
            errs.append("event cause: action_seq must be int >= 0 or null")
    for k in ("unit_id", "building_id"):
        if k in cause and not _int(cause[k]):
            errs.append(f"event cause: {k} must be int")
    return errs


def validate_action(action, game="battlecats"):
    if not isinstance(action, dict):
        return ["action: not an object"]
    name = action.get("action")
    if name not in ACTIONS[game]:
        return [f"action: unknown action {name!r} (allowed {ACTIONS[game]})"]
    errs = []
    if game == "battlecats":
        if name == "spawn" and action.get("unit") not in UNITS[game]:
            errs.append("action: spawn needs unit in " + str(UNITS[game]))
    else:
        if name == "build":
            if action.get("building") not in BUILDABLE:
                errs.append("action: build needs building in " + str(BUILDABLE))
            if not (_int(action.get("x")) and _int(action.get("y"))):
                errs.append("action: build needs int x,y")
        elif name == "upgrade":
            if not _int(action.get("building_id")):
                errs.append("action: upgrade needs int building_id")
        elif name == "train":
            if action.get("unit") not in UNITS[game]:
                errs.append("action: train needs unit in " + str(UNITS[game]))
        elif name == "deploy":
            if action.get("unit") not in UNITS[game]:
                errs.append("action: deploy needs unit in " + str(UNITS[game]))
            if not (_int(action.get("x")) and _int(action.get("y"))):
                errs.append("action: deploy needs int x,y")
    return errs


def validate_event(ev, game="battlecats"):
    if not isinstance(ev, dict) or not _int(ev.get("tick")) or "event" not in ev:
        return ["event: needs int tick and 'event'"]
    kind = ev["event"]
    req = EVENTS[game].get(kind) or COMMON_EVENTS.get(kind)
    if req is None:
        return [f"event: unknown event {kind!r}"]
    errs = []
    _need(ev, req, errs, f"event {kind}")
    if kind == "invalid_action" and ev.get("reason") not in INVALID_REASONS:
        errs.append(f"event invalid_action: reason {ev.get('reason')!r} not in INVALID_REASONS")
    if "cause" in ev:  # 省略可能な追加項目(後方互換)。あるときだけ形を確かめる
        errs += validate_cause(ev["cause"])
    return errs


def validate_state(st, game="battlecats"):
    errs = []
    if not isinstance(st, dict):
        return ["state: not an object"]
    _need(st, ("tick", "money", "base_hp", "units"), errs, "state")
    if errs:
        return errs
    if not _int(st["tick"]) or st["tick"] < 0:
        errs.append("state: tick must be int >= 0")
    for k in ("money", "base_hp"):
        if not (isinstance(st[k], list) and len(st[k]) == 2 and all(_int(v) for v in st[k])):
            errs.append(f"state: {k} must be [int, int]")
    if not isinstance(st["units"], list):
        errs.append("state: units must be list")
    for u in st["units"] if isinstance(st["units"], list) else ():
        if not (isinstance(u, dict) and u.get("owner") in (0, 1) and u.get("type") in UNITS[game] and _int(u.get("id")) and _int(u.get("hp"))):
            errs.append(f"state: bad unit {u}")
        elif game == "battlecats" and not _num(u.get("position")):
            errs.append(f"state: unit needs numeric position: {u}")
        elif game == "clash" and not (_int(u.get("x")) and _int(u.get("y"))):
            errs.append(f"state: unit needs int x,y: {u}")
    if game == "clash":
        _need(st, ("buildings",), errs, "state")
        if not errs:
            for b in st["buildings"]:
                if not (isinstance(b, dict) and b.get("owner") in (0, 1) and b.get("type") in BUILDINGS and all(_int(b.get(k)) for k in ("id", "x", "y", "hp", "level"))):
                    errs.append(f"state: bad building {b}")
    return errs


def validate_summary(sm, game="battlecats"):
    errs = []
    if not isinstance(sm, dict):
        return ["summary: not an object"]
    _need(sm, ("schema_version", "game", "winner", "ticks", "seed", "action_count", "invalid_actions",
               "invalid_action_rate", "damage_dealt", "money"), errs, "summary")
    if errs:
        return errs
    errs += check_schema_version(sm["schema_version"], "summary")
    if sm["game"] != game:
        errs.append(f"summary: game must be '{game}'")
    if sm["winner"] not in (None, 0, 1):
        errs.append("summary: winner must be null, 0 or 1")
    for k in ("ticks", "action_count", "invalid_actions"):
        if not _int(sm[k]) or sm[k] < 0:
            errs.append(f"summary: {k} must be int >= 0")
    if not _int(sm["seed"]):  # 負のシードも使われる(play-console の --seed -1 など)
        errs.append("summary: seed must be int")
    rate = sm["invalid_action_rate"]
    if not (_num(rate) and 0 <= rate <= 1):
        errs.append("summary: invalid_action_rate must be a number in [0, 1]")
    key = "base_hp" if game == "battlecats" else "destruction_pct"
    if key not in sm:
        errs.append(f"summary: missing '{key}'")
    for k in ("damage_dealt", "money", key):
        if k in sm and not _pair(sm[k]):
            errs.append(f"summary: {k} must be [number, number]")
    ver = parse_version(sm["schema_version"])
    if ver is not None and ver >= METRICS_SINCE:  # 省略可能な追加指標(0.2 以降のサマリーで、キーがあるときだけ)
        errs += validate_summary_metrics(sm, game)
    return errs


def _pair(x):
    """陣営0・1の数値2要素のリスト(bool は数値として扱わない)。"""
    return isinstance(x, list) and len(x) == 2 and all(_num(e) for e in x)


def validate_replay_line(line, game=None):
    """リプレイ(JSONL)の1行。header の game を以降の行で使う。戻り値: (エラー, game)"""
    if not isinstance(line, dict) or "type" not in line:
        return ["replay: line needs 'type'"], game
    t = line["type"]
    if t == "header":
        errs = []
        _need(line, ("schema_version", "game", "seed"), errs, "replay header")
        if not errs:
            errs += check_schema_version(line["schema_version"], "replay header")
            if line["game"] not in GAMES:
                errs.append("replay header: unknown game")
            else:
                game = line["game"]
        return errs, game
    if game is None:
        return ["replay: header must come first"], game
    body = {k: v for k, v in line.items() if k != "type"}
    if t == "event":
        return validate_event(body, game), game
    if t == "state":
        return validate_state(body, game), game
    if t == "summary":
        return validate_summary(body, game), game
    return [f"replay: unknown type {t!r}"], game


def validate_replay(lines):
    errs, game, last_tick = [], None, None
    last = len(lines) - 1
    for i, line in enumerate(lines):
        e, game = validate_replay_line(line, game)
        errs += [f"line {i + 1}: {x}" for x in e]
        t = line.get("type") if isinstance(line, dict) else None
        if t == "header" and i != 0:
            errs.append(f"line {i + 1}: replay: header must appear only once, as the first line")
        elif t == "summary" and i != last:
            errs.append(f"line {i + 1}: replay: summary must appear only once, as the last line")
        elif t in ("state", "event") and _int(line.get("tick")):
            if last_tick is not None and line["tick"] < last_tick:
                errs.append(f"line {i + 1}: replay: tick {line['tick']} is smaller than the previous tick {last_tick}")
            else:
                last_tick = line["tick"]
    if not lines or lines[0].get("type") != "header":
        errs.append("replay: first line must be header")
    if not lines or lines[-1].get("type") != "summary":
        errs.append("replay: last line must be summary")
    return errs


def validate_rule_bot(doc):
    errs = []
    if not isinstance(doc, dict):
        return ["rule bot: not an object"]
    _need(doc, ("schema_version", "game", "rules"), errs, "rule bot")
    if errs:
        return errs
    errs += check_schema_version(doc["schema_version"], "rule bot")
    game = doc["game"]
    if game not in GAMES:
        return errs + ["rule bot: unknown game"]
    for i, r in enumerate(doc["rules"]):
        w = f"rule[{i}]"
        if not isinstance(r, dict) or "when" not in r or "do" not in r:
            errs.append(f"{w}: needs 'when' and 'do'")
            continue
        cond = r["when"]
        if cond != "always":
            allc = cond.get("all") if isinstance(cond, dict) else None
            if not isinstance(allc, list) or not allc:
                errs.append(f"{w}: when must be 'always' or {{'all': [...]}}")
            else:
                for c in allc:
                    if not (isinstance(c, dict) and c.get("var") in RULE_VARS and c.get("op") in RULE_OPS and _num(c.get("value"))):
                        errs.append(f"{w}: bad condition {c} (vars {RULE_VARS}, ops {RULE_OPS})")
        errs += [f"{w}: {e}" for e in validate_action(r["do"], game)]
    return errs
