"""観測から、判断1回分の画面(見出し・盤面・凡例・状態・ユニット一覧・建物一覧)のテキストを作る。

入力は観測とカタログだけ(2.7)。ゲームのルールは計算せず、観測にある値を描くだけにする。
盤面の行は半角の英数字と記号だけで描く(9.4)。凡例などの説明は日本語。
"""
from .messages import BUILDING_NAMES, UNIT_NAMES, side_label

LANE_COLS = 50
DEFAULT_LANE_LENGTH = 100

# 盤面の記号(自分=大文字、相手=小文字)
UNIT_SYMBOLS = {
    "battlecats": {"swordsman": "S", "shield": "D", "archer": "A"},
    "clash": {"soldier": "S", "archer": "A"},
}
BUILDING_SYMBOLS = {"town_hall": "H", "tower": "T", "mine": "M", "wall": "W", "barracks": "B"}
OVERLAP = "*"
EMPTY = "."          # にゃんこ型の空き / クラクラ型の自分の建設可能範囲の空き
EMPTY_OTHER = ","    # クラクラ型のそれ以外の空き
OBSTACLE = "#"       # クラクラ型の地形(観測の map.obstacles)

SIDE_NAMES = ("先手", "後手")


def _symbol(table, kind, mine):
    c = table.get(kind, "?")
    return c.upper() if mine else c.lower()


def _put(cells, i, c, empty):
    cells[i] = c if cells[i] in empty else OVERLAP


def _lane_col(position, lane_length):
    """レーン上の位置を盤面の列に写す(replay viewer と同じ写像)。"""
    return max(0, min(LANE_COLS - 1, int(position * LANE_COLS / (lane_length + 1))))


def _battlecats_board(obs, cat, me):
    lane_length = cat.get("lane_length", DEFAULT_LANE_LENGTH)
    row = [EMPTY] * LANE_COLS
    for key, mine in (("my_units", True), ("enemy_units", False)):
        for u in obs.get(key) or ():
            _put(row, _lane_col(u.get("position", 0), lane_length),
                 _symbol(UNIT_SYMBOLS["battlecats"], u.get("type"), mine), (EMPTY,))
    lane = "|" + "".join(row) + "|"
    scale = "0" + str(lane_length).rjust(len(lane) - 1)
    return [lane, scale]


def _clash_board(obs, cat, me):
    mp = obs.get("map") or cat.get("map") or {}
    w, h = mp.get("width", 0), mp.get("height", 0)
    ranges = cat.get("build_x_range") or []
    x0, x1 = ranges[me] if me in (0, 1) and len(ranges) == 2 else (0, -1)
    grid = [[EMPTY if x0 <= x <= x1 else EMPTY_OTHER for x in range(w)] for _ in range(h)]
    empty = (EMPTY, EMPTY_OTHER)
    for cell in mp.get("obstacles") or ():
        if isinstance(cell, (list, tuple)) and len(cell) == 2:
            x, y = cell
            if isinstance(x, int) and isinstance(y, int) and 0 <= x < w and 0 <= y < h:
                grid[y][x] = OBSTACLE

    def place(items, table, mine):
        for it in items or ():
            x, y = it.get("x"), it.get("y")
            if isinstance(x, int) and isinstance(y, int) and 0 <= x < w and 0 <= y < h:
                _put(grid[y], x, _symbol(table, it.get("type"), mine), empty)

    place(obs.get("my_buildings"), BUILDING_SYMBOLS, True)
    place(obs.get("enemy_buildings"), BUILDING_SYMBOLS, False)
    place(obs.get("my_units"), UNIT_SYMBOLS["clash"], True)
    place(obs.get("enemy_units"), UNIT_SYMBOLS["clash"], False)

    label = max(2, len(str(max(h - 1, 0))))
    pad = " " * (label + 1)
    tens = pad + "".join(str(x // 10 % 10) if x >= 10 else " " for x in range(w))
    ones = pad + "".join(str(x % 10) for x in range(w))
    rows = [f"{y:>{label}} " + "".join(grid[y]) for y in range(h)]
    return [tens, ones] + rows


def render_board(game, obs, cat, me):
    """盤面の行(半角の英数字と記号だけ)のリスト。"""
    if game == "clash":
        return _clash_board(obs, cat, me)
    return _battlecats_board(obs, cat, me)


def render_legend(game, cat=None):
    """盤面の記号の意味(凡例)。兵舎・地形はカタログにあるときだけ載せる(モックの凡例は変えない)。"""
    if game == "clash":
        units = " ".join(f"{UNIT_SYMBOLS['clash'][u]}={n}" for u, n in UNIT_NAMES["clash"].items())
        shown = (cat or {}).get("buildings") or {}
        blds = " ".join(f"{s}={BUILDING_NAMES[b]}" for b, s in BUILDING_SYMBOLS.items()
                        if b != "barracks" or b in shown)
        terrain = f" {OBSTACLE}=地形" if "obstacles" in (cat or {}) else ""
        return (f"凡例: 大文字=あなた 小文字=相手 {blds} {units} {OVERLAP}=重なり{terrain}\n"
                f"      {EMPTY}=あなたが建設できる空きマス {EMPTY_OTHER}=それ以外の空きマス"
                " 上の目盛り=x(十の位・一の位) 左の目盛り=y")
    units = " ".join(f"{UNIT_SYMBOLS['battlecats'][u]}={n}" for u, n in UNIT_NAMES["battlecats"].items())
    return f"凡例: 大文字=あなた 小文字=相手 {units} {OVERLAP}=2体以上 {EMPTY}=空き"


def _side_name(player):
    return SIDE_NAMES[player] if player in (0, 1) else "不明"


def render_heading(obs, cat, me):
    return f"==== tick {obs.get('tick')} / {cat.get('max_ticks')} ・ あなた: {_side_name(me)} ===="


def render_status(game, obs, cat, me):
    line = (f"[状態] 資金 {obs.get('money')}円 収入 {obs.get('income')}/{cat.get('income_every')}tick"
            f" 基地HP あなた {obs.get('my_base_hp')} / 相手 {obs.get('enemy_base_hp')}")
    if game == "clash":
        line += f" 訓練済み {obs.get('trained')}体"
    waiting = _cooldown_text(game, obs.get("spawn_cooldowns"))
    return f"{line} {waiting}" if waiting else line


def _cooldown_text(game, cooldowns):
    """観測の召喚の残り待ち時間(省略可能)のうち、0より大きいものだけ。無ければ空文字。"""
    if not isinstance(cooldowns, dict):
        return ""
    names = UNIT_NAMES.get(game, {})
    parts = [f"{names.get(u, u)}あと{left}tick" for u, left in cooldowns.items()
             if isinstance(left, int) and not isinstance(left, bool) and left > 0]
    return "召喚待ち " + " ".join(parts) if parts else ""


def _unit_text(game, u):
    name = UNIT_NAMES.get(game, {}).get(u.get("type"), str(u.get("type")))
    where = f"({u.get('x')},{u.get('y')})" if game == "clash" else f"位置{u.get('position')}"
    return f"{name}#{u.get('id')} HP{u.get('hp')} {where}"


def _building_text(b):
    name = BUILDING_NAMES.get(b.get("type"), str(b.get("type")))
    return f"{name}#{b.get('id')} ({b.get('x')},{b.get('y')}) HP{b.get('hp')} Lv{b.get('level')}"


def _listing(title, obs, keys, fmt, me):
    lines = [title]
    for key, player in ((keys[0], me), (keys[1], 1 - me if me in (0, 1) else None)):
        items = obs.get(key) or []
        body = ", ".join(fmt(it) for it in items) if items else "なし"
        lines.append(f"  {side_label(player, me)}: {body}")
    return lines


def render_units(game, obs, me):
    return _listing("[ユニット]", obs, ("my_units", "enemy_units"), lambda u: _unit_text(game, u), me)


def render_buildings(obs, me):
    return _listing("[建物]", obs, ("my_buildings", "enemy_buildings"), _building_text, me)


def _base_labels(me):
    first = f"先手基地({side_label(0, me)})"
    second = f"後手基地({side_label(1, me)})"
    return f"左端={first} 右端={second}"


def render_turn(game, obs, cat, me):
    """判断1回分の画面のテキスト(見出し、盤面、凡例、状態、ユニット一覧、クラクラ型は建物一覧)。"""
    lines = [render_heading(obs, cat, me)]
    if game == "clash":
        lines.append("[盤面]")
    else:
        lines.append(f"[盤面] {_base_labels(me)}")
    lines += render_board(game, obs, cat, me)
    lines.append(render_legend(game, cat))
    lines.append(render_status(game, obs, cat, me))
    lines += render_units(game, obs, me)
    if game == "clash":
        lines += render_buildings(obs, me)
    return "\n".join(lines)
