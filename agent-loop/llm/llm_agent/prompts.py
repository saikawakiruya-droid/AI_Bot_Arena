"""日本語の問い合わせの組み立て: システム文(試合中固定)とユーザー文(判断ごと)。

渡すのは観測とカタログ(ルールの値)と直近の出来事・前回の結果・操作者の指示メモだけで、
実行できる行動の絞り込みや有利不利の計算・戦略の助言は加えない(要件 1.3)。
並べ替えは表示の順だけで、値は観測・カタログのまま写す。
"""
import json
from dataclasses import dataclass

from .digest import BUILDING_NAMES, REASON_NAMES, UNIT_NAMES
from .schemas import ACTION_FIELDS, BUILDABLE, UNITS

MAX_UNITS_LISTED = 12

# 陣営ごとの2要素の配列を持つカタログの項目(自陣の要素だけを載せる。選択であり計算しない)
PER_SEAT_KEYS = ("build_x_range", "deploy_x_range", "town_hall_positions")

GAME_TITLES = {"battlecats": "にゃんこ型の対戦ゲーム", "clash": "クラクラ型の対戦ゲーム"}

GAME_RULES = {
    "battlecats": (
        "1本のレーンの両端にそれぞれの陣営の基地がある。資金を使ってユニットを召喚すると、"
        "ユニットは自分の基地から敵の基地へ向かって進み、射程に入った敵のユニットや基地を攻撃する。"
        "資金は一定の tick ごとに収入の分だけ増える。収入アップで収入を上げられる。"
        "敵の基地HPを0にした陣営が勝つ。"
    ),
    "clash": (
        "盤面(グリッド)の両側にそれぞれの陣営のタウンホールがある。資金を使って建物を建設・強化し、"
        "兵舎でユニットを訓練して出撃させる。出撃したユニットは敵の建物やユニットへ向かって進み攻撃する。"
        "資金は一定の tick ごとに収入の分だけ増える。敵のタウンホールを破壊した陣営が勝つ"
        "(最大tickまでに決まらなければ、敵の建物を多く壊した方が勝つ)。"
    ),
}

ACTION_NAMES = {
    "battlecats": {"spawn": "召喚", "upgrade_income": "収入アップ", "wait": "待機"},
    "clash": {"build": "建設", "upgrade": "強化", "train": "訓練", "deploy": "出撃", "wait": "待機"},
}

REASON_PLACEHOLDER = "選んだ理由(80文字以内)"


@dataclass(frozen=True)
class PromptContext:
    recent: tuple = ()                 # 直近の出来事の行(古い順。最大 recent_events 件)
    omitted: int = 0                   # 上限を超えて省いた件数
    last_action: dict | None = None    # 前回の自分の行動
    last_valid: bool | None = None     # エンジンでの結果(未通知なら None)
    last_reason: str | None = None     # 無効の理由(契約の INVALID_REASONS の語)
    max_ticks: int | None = None       # 表示用の最大tick(カタログの max_ticks。無ければ省く)


def _compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _check(game, player=0):
    if game not in ACTION_FIELDS:
        raise ValueError(f"知らないゲームです: {game!r}(選べる値: {', '.join(ACTION_FIELDS)})")
    if player not in (0, 1):
        raise ValueError(f"陣営は 0 か 1 です(受け取った値: {player!r})")


def _own_catalog(catalog, player):
    out = dict(catalog)
    for k in PER_SEAT_KEYS:
        v = out.get(k)
        if isinstance(v, list) and len(v) == 2:
            out[k] = v[player]
    return out


def _example(game, name, with_reason):
    """全項目を書いた形の例(行動に不要な項目にも語彙の先頭の値を入れる)。"""
    doc = {"reason": REASON_PLACEHOLDER} if with_reason else {}
    doc["action"] = name
    if game == "battlecats":
        doc["unit"] = UNITS[game][0]
    else:
        doc.update({"building": BUILDABLE[0], "unit": UNITS[game][0], "x": 0, "y": 0, "building_id": 0})
    return doc


def build_system(game, catalog, player, with_reason):
    """システム文。同じ入力なら同じ文字列(ボットの生成時に1回だけ作る)。"""
    _check(game, player)
    per_seat = [k for k in PER_SEAT_KEYS if isinstance(catalog.get(k), list) and len(catalog[k]) == 2]
    lines = [
        f"あなたは{GAME_TITLES[game]}の陣営{player}の指揮官です。各判断で行動を1つ選びます。",
        "",
        "## ゲーム",
        GAME_RULES[game],
        "",
        "## ルールの値(JSON)",
    ]
    if per_seat:
        lines.append(f"{'・'.join(per_seat)} はあなたの陣営(陣営{player})の値です。")
    lines += [
        _compact(_own_catalog(catalog, player)),
        "",
        "## 出力の約束",
        "- JSON のオブジェクトを1つだけ返す。説明の文章など JSON 以外の文字は書かない",
        "- すべての項目を書く。行動に不要な項目は任意の値でよい",
        "- 実行できない行動(資金不足など)はエンジンが無効にし、その判断では何もしない",
    ]
    if with_reason:
        lines.append("- reason にはその行動を選んだ理由を80文字以内で書く")
    lines += ["", "## 行動の種類ごとの形の例"]
    for name in ACTION_FIELDS[game]:
        lines.append(f"- {name}({ACTION_NAMES[game][name]}): {_compact(_example(game, name, with_reason))}")
    return "\n".join(lines)


def _unit_name(game, kind):
    ja = UNIT_NAMES[game].get(kind)
    return f"{ja}({kind})" if ja else str(kind)


def _building_name(kind):
    ja = BUILDING_NAMES.get(kind)
    return f"{ja}({kind})" if ja else str(kind)


def _front_sorted(game, units, toward_high):
    """前線に近い順(表示の順だけ)。陣営0 は位置(x)の大きい方へ、陣営1 は小さい方へ進む。"""
    key = "position" if game == "battlecats" else "x"

    def k(u):
        p = u.get(key)
        p = p if isinstance(p, (int, float)) and not isinstance(p, bool) else 0
        return (-p if toward_high else p, u.get("id") if isinstance(u.get("id"), int) else 0)
    return sorted(units, key=k)


def _unit_line(game, u):
    where = f"位置{u.get('position')}" if game == "battlecats" else f"({u.get('x')},{u.get('y')})"
    return f"- {_unit_name(game, u.get('type'))} id{u.get('id')} HP{u.get('hp')} {where}"


def _units_block(game, label, units, toward_high):
    if not units:
        return [f"{label}のユニット: なし"]
    shown = _front_sorted(game, units, toward_high)[:MAX_UNITS_LISTED]
    lines = [f"{label}のユニット({len(units)}体。前線に近い順):"]
    lines += [_unit_line(game, u) for u in shown]
    if len(units) > MAX_UNITS_LISTED:
        lines.append(f"- ほか {len(units) - MAX_UNITS_LISTED} 体")
    return lines


def _buildings_block(label, buildings):
    if not buildings:
        return [f"{label}の建物: なし"]
    lines = [f"{label}の建物({len(buildings)}件):"]
    for b in buildings:
        lines.append(f"- {_building_name(b.get('type'))} id{b.get('id')} ({b.get('x')},{b.get('y')}) "
                     f"HP{b.get('hp')} Lv{b.get('level')}")
    return lines


def _last_action_line(ctx):
    if ctx.last_action is None:
        return "前回のあなたの行動: なし"
    text = f"前回のあなたの行動: {_compact(ctx.last_action)} → "
    if ctx.last_valid is None:
        return text + "結果は未通知"
    if ctx.last_valid:
        return text + "有効"
    if ctx.last_reason is None:
        return text + "無効"
    ja = REASON_NAMES.get(ctx.last_reason)
    reason = f"{ja}({ctx.last_reason})" if ja else str(ctx.last_reason)
    return text + f"無効(理由: {reason})"


def build_user(game, obs, ctx):
    """ユーザー文(判断ごと)。観測・直近の出来事・前回の結果・操作者の指示メモ。"""
    _check(game)
    me = obs.get("player", 0)
    toward_high = me == 0
    tick = f"tick {obs.get('tick')}" + (f"/{ctx.max_ticks}" if ctx.max_ticks is not None else "")
    lines = [
        f"{tick}(あなたは陣営{me})",
        f"資金 {obs.get('money')}、収入 {obs.get('income')}",
        f"基地HP: 味方 {obs.get('my_base_hp')}、敵 {obs.get('enemy_base_hp')}",
    ]
    if game == "battlecats":
        cds = obs.get("spawn_cooldowns")
        if isinstance(cds, dict):
            parts = [f"{_unit_name(game, k)} {v}" for k, v in cds.items()]
            lines.append("召喚のクールタイム(残りtick): " + "、".join(parts))
    else:
        m = obs.get("map") or {}
        board = f"盤面: 幅{m.get('width')}×高さ{m.get('height')}"
        obstacles = m.get("obstacles")
        if obstacles:
            board += "、障害物 " + " ".join(f"({p[0]},{p[1]})" for p in obstacles)
        lines.append(board)
        trained = f"訓練済み: {obs.get('trained')}"
        tu = obs.get("trained_units")
        if isinstance(tu, dict):
            trained += "(" + "、".join(f"{_unit_name(game, k)} {v}" for k, v in tu.items()) + ")"
        lines.append(trained)
        if "training" in obs:
            tr = obs.get("training") or []
            lines.append("訓練中: " + ("、".join(f"{_unit_name(game, t.get('unit'))} 残り{t.get('remaining')}tick"
                                                for t in tr) or "なし"))
        lines += _buildings_block("味方", obs.get("my_buildings") or [])
        lines += _buildings_block("敵", obs.get("enemy_buildings") or [])
    lines += _units_block(game, "味方", obs.get("my_units") or [], toward_high)
    lines += _units_block(game, "敵", obs.get("enemy_units") or [], not toward_high)
    lines.append("選べる行動: " + "、".join(str(a) for a in obs.get("available_actions") or []))
    lines.append(_last_action_line(ctx))
    if ctx.recent or ctx.omitted > 0:
        lines.append("直近の出来事(古い順):")
        lines += [f"- {r}" for r in ctx.recent]
        if ctx.omitted > 0:
            lines.append(f"(ほか {ctx.omitted} 件は省略)")
    else:
        lines.append("直近の出来事: なし")
    notes = obs.get("operator_notes")
    if notes:
        lines.append("操作者の指示:")
        lines += [f"- (t{n.get('tick')}) {n.get('text')}" for n in notes]
    lines.append("行動を JSON で1つ返してください。")
    return "\n".join(lines)


def build_messages(system, user):
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
