"""ゲームごとの応答の JSON スキーマと、応答の文字列から契約の行動への整形・確認。

語彙は契約(arena_interface.validate の ACTIONS・UNITS・BUILDABLE)から作り、重複して定義しない。
資金・範囲・クールタイムなど状態に依存する有効・無効は見ない(エンジンが判定する)。
"""
import json

try:
    from arena_interface.validate import ACTIONS, BUILDABLE, UNITS, validate_action
except ImportError:  # 読み込みパスが未設定なら契約のフォルダを足す
    from . import bootstrap
    bootstrap.add_paths()
    from arena_interface.validate import ACTIONS, BUILDABLE, UNITS, validate_action

REASON_MAX_CHARS = 80

# ゲーム→行動→残す引数(契約 5. の表と同じ)
ACTION_FIELDS = {
    "battlecats": {"spawn": ("unit",), "upgrade_income": (), "wait": ()},
    "clash": {"build": ("building", "x", "y"), "upgrade": ("building_id",), "train": ("unit",),
              "deploy": ("unit", "x", "y"), "wait": ()},
}

_INT_FIELDS = ("x", "y", "building_id")


def _check_game(game):
    if game not in ACTION_FIELDS:
        raise ValueError(f"知らないゲームです: {game!r}(選べる値: {', '.join(ACTION_FIELDS)})")


def _vocab(game, field):
    """文字列の項目の選べる値(契約の定数)。"""
    return UNITS[game] if field == "unit" else BUILDABLE


def action_schema(game, with_reason=False):
    """応答が従う JSON スキーマ。全項目必須・余分な項目なし。with_reason なら先頭に理由の欄。"""
    _check_game(game)
    props = {}
    if with_reason:
        props["reason"] = {"type": "string"}
    props["action"] = {"type": "string", "enum": list(ACTIONS[game])}
    if game == "battlecats":
        props["unit"] = {"type": "string", "enum": list(UNITS[game])}
    else:
        props["building"] = {"type": "string", "enum": list(BUILDABLE)}
        props["unit"] = {"type": "string", "enum": list(UNITS[game])}
        for k in _INT_FIELDS:
            props[k] = {"type": "integer"}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _load_object(text):
    """(辞書, None) か (None, 日本語の詳細)。"""
    if not isinstance(text, str):
        return None, f"応答が文字列ではありません({type(text).__name__})"
    try:
        doc = json.loads(text)
    except ValueError as e:
        return None, f"応答が JSON として読めません: {e}"
    if not isinstance(doc, dict):
        return None, f"応答が JSON のオブジェクトではありません({type(doc).__name__})"
    return doc, None


def _field_error(game, field, value):
    if field in _INT_FIELDS:
        if not isinstance(value, int) or isinstance(value, bool):
            return f"項目 {field} は整数が必要です(受け取った値: {value!r})"
        return None
    allowed = _vocab(game, field)
    if value not in allowed:
        return f"項目 {field} は {', '.join(allowed)} のいずれかが必要です(受け取った値: {value!r})"
    return None


def parse_action(text, game):
    """応答の文字列を契約の行動に整形する。(行動, None) か (None, 日本語の詳細)。"""
    _check_game(game)
    doc, detail = _load_object(text)
    if detail:
        return None, detail
    name = doc.get("action")
    allowed = ACTIONS[game]
    if "action" not in doc:
        return None, f"項目 action がありません(選べる値: {', '.join(allowed)})"
    if not isinstance(name, str) or name not in allowed:
        return None, f"知らない行動 action={name!r} です(選べる値: {', '.join(allowed)})"
    fields = ACTION_FIELDS[game][name]
    errs = []
    for f in fields:
        if f not in doc:
            errs.append(f"行動 {name} に項目 {f} がありません")
        else:
            e = _field_error(game, f, doc[f])
            if e:
                errs.append(e)
    if errs:
        return None, "; ".join(errs)
    action = {"action": name, **{f: doc[f] for f in fields}}
    contract_errs = validate_action(action, game)
    if contract_errs:  # 上の確認と契約の検証は一致する想定。食い違えば契約を優先する
        return None, "契約の行動として不適合です: " + "; ".join(contract_errs)
    return action, None


def extract_reason(text):
    """with_reason の応答から理由の欄を取り出す(記録用、80文字まで)。無い・文字列でないなら None。"""
    doc, detail = _load_object(text)
    if detail:
        return None
    reason = doc.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return None
    return reason.strip()[:REASON_MAX_CHARS]
