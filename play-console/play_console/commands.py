"""操作一覧(MenuItem)の生成と、入力行から契約の行動への解釈。

返す行動は必ず契約の形式検証(validate_action)を通す。資金・範囲などゲーム状態による
有効・無効の判定はしない(エンジンに委ねる)。
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from arena_interface.validate import validate_action

from .messages import ACTION_TEXT, BUILDING_NAMES, UNIT_NAMES


@dataclass(frozen=True)
class MenuItem:
    number: int                 # ゲームごとに固定(観測で選べない行動の番号は欠番)
    action: str                 # 契約の行動名
    fixed: dict                 # 例 {"unit": "swordsman"}
    args: tuple                 # 不足時に促す引数名("x", "y", "building_id")
    command: str                # 例 "spawn swordsman", "build tower <x> <y>"
    label: str                  # 例 "剣士を召喚(50円)"


@dataclass(frozen=True)
class ArgRequest:
    """引数が不足しているときの「次に聞くこと」。

    name が "unit" / "building"(種類の指定)のときは item は None で、choices に候補の操作が入る。
    """
    item: Optional[MenuItem]
    filled: dict
    name: str
    prompt: str
    choices: tuple = field(default=())


class Meta(Enum):
    HELP = "help"
    STATUS = "status"
    QUIT = "quit"


class ParseError(ValueError):
    """入力を解釈できなかった理由(日本語)。"""


_META = {"help": Meta.HELP, "h": Meta.HELP, "?": Meta.HELP, "？": Meta.HELP,
         "status": Meta.STATUS, "s": Meta.STATUS, "quit": Meta.QUIT, "q": Meta.QUIT}

# コマンドの動詞 -> 契約の行動名(英語名と日本語名)
_VERBS = {
    "battlecats": {"spawn": "spawn", "upgrade": "upgrade_income", "upgrade_income": "upgrade_income",
                   "wait": "wait"},
    "clash": {"build": "build", "upgrade": "upgrade", "train": "train", "deploy": "deploy", "wait": "wait"},
}
for _g, _texts in ACTION_TEXT.items():
    for _a, _t in _texts.items():
        _VERBS[_g][_t] = _a

# 種類を指定する行動: 行動名 -> 種類のキー
_KIND_KEY = {"spawn": "unit", "train": "unit", "deploy": "unit", "build": "building"}
_KIND_TEXT = {"unit": "ユニットの種類", "building": "建物の種類"}
_ARG_TEXT = {"x": "x座標", "y": "y座標", "building_id": "建物ID"}


def _get(d, *keys):
    for k in keys:
        if not isinstance(d, dict) or k not in d:
            return "?"
        d = d[k]
    return d


def _menu_spec(game, obs, cat):
    """(番号, 行動, 固定値, 引数, コマンド, 説明) の全一覧(観測で絞る前)。"""
    rows = []
    if game == "battlecats":
        for i, (u, name) in enumerate(UNIT_NAMES["battlecats"].items(), start=1):
            rows.append((i, "spawn", {"unit": u}, (), f"spawn {u}",
                         f"{name}を召喚({_get(cat, 'units', u, 'cost')}円)"))
        up = cat.get("upgrade_income", {})
        rows.append((4, "upgrade_income", {}, (), "upgrade",
                     f"収入アップ({_get(up, 'cost')}円、収入 +{_get(up, 'step')}、上限 {_get(up, 'cap')})"))
        rows.append((5, "wait", {}, (), "wait", "待機"))
        return rows
    for i, b in enumerate(("tower", "mine", "wall"), start=1):
        rows.append((i, "build", {"building": b}, ("x", "y"), f"build {b} <x> <y>",
                     f"{BUILDING_NAMES[b]}を建設({_get(cat, 'buildings', b, 'cost')}円)"))
    up = cat.get("upgrade", {})
    rows.append((4, "upgrade", {}, ("building_id",), "upgrade <建物ID>",
                 f"建物を強化({_get(up, 'cost_per_level')}円×現在のレベル、最大レベル {_get(up, 'max_level')})"))
    units = list(UNIT_NAMES["clash"].items())
    for i, (u, name) in enumerate(units, start=5):
        rows.append((i, "train", {"unit": u}, (), f"train {u}",
                     f"{name}を訓練({_get(cat, 'units', u, 'train_cost')}円)"))
    trained = (obs or {}).get("trained", "?")
    for i, (u, name) in enumerate(units, start=7):
        rows.append((i, "deploy", {"unit": u}, ("x", "y"), f"deploy {u} <x> <y>",
                     f"{name}を出撃(訓練済み {trained} 体)"))
    rows.append((9, "wait", {}, (), "wait", "待機"))
    return rows


def build_menu(game, obs, cat):
    """観測で選べる行動だけの操作一覧(番号は固定)。"""
    available = set((obs or {}).get("available_actions") or ())
    return [MenuItem(*row) for row in _menu_spec(game, obs, cat) if row[1] in available]


def _board(obs, cat):
    mp = (obs or {}).get("map") or cat.get("map") or {}
    return mp.get("width"), mp.get("height")


def _arg_prompt(game, item, name, obs, cat):
    width, height = _board(obs, cat)
    if name == "x":
        if item.action == "build":
            ranges = cat.get("build_x_range") or []
            player = (obs or {}).get("player")
            if player in (0, 1) and len(ranges) == 2:
                x0, x1 = ranges[player]
                return f"x座標(建設できるのは {x0}〜{x1})"
        if width is not None:
            return f"x座標(0〜{width - 1})"
        return "x座標"
    if name == "y":
        return f"y座標(0〜{height - 1})" if height is not None else "y座標"
    if name == "building_id":
        blds = (obs or {}).get("my_buildings") or []
        if not blds:
            return "強化する建物のID(あなたの建物はありません)"
        cands = "、".join(f"{b.get('id')}={BUILDING_NAMES.get(b.get('type'), b.get('type'))}"
                         f"(レベル{b.get('level')})" for b in blds)
        return f"強化する建物のID(あなたの建物: {cands})"
    return _ARG_TEXT.get(name, name)


def _kind_names(game, key):
    return UNIT_NAMES.get(game, {}) if key == "unit" else BUILDING_NAMES


def _kind_request(game, key, choices):
    names = _kind_names(game, key)
    cands = "、".join(f"{i.fixed[key]}={names.get(i.fixed[key], i.fixed[key])}" for i in choices)
    return ArgRequest(None, {}, key, f"{_KIND_TEXT[key]}(候補: {cands})", tuple(choices))


def _resolve_kind(game, key, token, choices):
    names = _kind_names(game, key)
    word = token.lower()
    for item in choices:
        kind = item.fixed[key]
        if word == kind or token == names.get(kind):
            return item
    cands = "、".join(f"{i.fixed[key]}({names.get(i.fixed[key], i.fixed[key])})" for i in choices)
    raise ParseError(f"{_KIND_TEXT[key]}「{token}」は選べません。候補: {cands}")


def _to_int(name, token):
    try:
        return int(token)
    except ValueError:
        raise ParseError(f"{_ARG_TEXT.get(name, name)}は整数で入力してください(入力: '{token}')") from None


def _continue(game, item, filled, tokens, obs, cat):
    """引数の残りを tokens で埋め、足りなければ ArgRequest、揃えば検証済みの行動を返す。"""
    filled = dict(filled)
    missing = [a for a in item.args if a not in filled]
    if len(tokens) > len(missing):
        extra = " ".join(tokens[len(missing):])
        raise ParseError(f"余分な入力があります: '{extra}'(コマンドの形: {item.command})")
    for name, token in zip(missing, tokens):
        filled[name] = _to_int(name, token)
    rest = [a for a in item.args if a not in filled]
    if rest:
        return ArgRequest(item, filled, rest[0], _arg_prompt(game, item, rest[0], obs, cat))
    action = {"action": item.action, **item.fixed, **{a: filled[a] for a in item.args}}
    errors = validate_action(action, game)
    if errors:
        raise ParseError("行動の形式が正しくありません: " + "; ".join(errors))
    return action


def parse_line(game, line, menu, obs, cat):
    """1行を解釈する。戻り値は行動(dict)・ArgRequest・Meta のいずれか。解釈できなければ ParseError。"""
    tokens = (line or "").split()
    if not tokens:
        raise ParseError("入力が空です。番号かコマンドを入力してください(help でヘルプ)")
    head = tokens[0]
    meta = _META.get(head.lower())
    if meta is not None:
        if len(tokens) > 1:
            raise ParseError(f"余分な入力があります: '{' '.join(tokens[1:])}'")
        return meta
    try:
        number = int(head)
    except ValueError:
        number = None
    if number is not None:
        item = next((i for i in menu if i.number == number), None)
        if item is None:
            numbers = "、".join(str(i.number) for i in menu)
            raise ParseError(f"番号 {number} の操作はありません(選べる番号: {numbers})")
        return _continue(game, item, {}, tokens[1:], obs, cat)
    action = _VERBS.get(game, {}).get(head.lower(), _VERBS.get(game, {}).get(head))
    if action is None:
        raise ParseError(f"「{head}」は知らないコマンドです(help で操作一覧を表示)")
    choices = [i for i in menu if i.action == action]
    if not choices:
        raise ParseError(f"「{head}」は今は選べない操作です")
    key = _KIND_KEY.get(action)
    if key is None:
        return _continue(game, choices[0], {}, tokens[1:], obs, cat)
    if len(tokens) < 2:
        return _kind_request(game, key, choices)
    item = _resolve_kind(game, key, tokens[1], choices)
    return _continue(game, item, {}, tokens[2:], obs, cat)


def fill_arg(req, line, obs, cat):
    """促した引数への入力を解釈する。空行は取り消し(ParseError「取り消しました」)。"""
    tokens = (line or "").split()
    if not tokens:
        raise ParseError("取り消しました")
    game = (obs or {}).get("game") or cat.get("game")
    if req.item is None:
        item = _resolve_kind(game, req.name, tokens[0], req.choices)
        return _continue(game, item, {}, tokens[1:], obs, cat)
    return _continue(game, req.item, req.filled, tokens, obs, cat)


def format_command(game, action):
    """行動を、入力として解釈すると同じ行動に戻るコマンド文字列にする(自動操縦用)。

    契約の形式検証を通らない値(行動でない値を含む)は変換不能として None を返す。
    """
    if game not in _VERBS or validate_action(action, game):
        return None
    name = action["action"]
    if game == "battlecats":
        if name == "spawn":
            return f"spawn {action['unit']}"
        return "upgrade" if name == "upgrade_income" else "wait"
    if name == "build":
        return f"build {action['building']} {action['x']} {action['y']}"
    if name == "upgrade":
        return f"upgrade {action['building_id']}"
    if name == "train":
        return f"train {action['unit']}"
    if name == "deploy":
        return f"deploy {action['unit']} {action['x']} {action['y']}"
    return "wait"
