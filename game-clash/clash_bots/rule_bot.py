"""契約のルールJSONを上から評価して行動を返す、クラクラ型のルール型ボット。

- 構築時に契約の validate_rule_bot で検証し、不適合(game が clash 以外を含む)なら RuleBotError
- 条件をすべて満たした最初のルールの行動を返す。どれも選ばれなければ待機
- ルールの座標は先手(左側)から見たもの。観測の player が 1 のとき、build・deploy の x を
  map.width - 1 - x に反転した行動を作る(幅は観測の map、無ければカタログの map から読む)
- catalog があるとき、反転後の行動で can_execute が偽のルールは飛ばす(カタログの盤面の大きさが観測と違えば、
  建設・出撃の範囲を観測の盤面に合わせて判定する。別のシナリオのカタログでも後手の範囲を取り違えない)
- 状態を持たず、返す行動は毎回新しい辞書(同じ観測には常に同じ行動)

エンジンは import せず、観測とカタログの辞書だけを使う。
"""
import copy
import operator

from arena_interface.validate import validate_rule_bot

from .feasibility import can_execute, fit_to_board
from .rule_ja import GAME, parse_rules_ja

_OPS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt, "==": operator.eq, "!=": operator.ne}
_MIRRORED = ("build", "deploy")


class RuleBotError(ValueError):
    """契約のルール型ボットの形式に適合しない JSON。日本語の理由と契約の検証の詳細を持つ。"""

    def __init__(self, reason, details=()):
        self.reason = reason
        self.details = list(details)
        text = reason if not self.details else reason + "(詳細: " + "; ".join(self.details) + ")"
        super().__init__(text)


def _validate(doc):
    if not isinstance(doc, dict):
        raise RuleBotError("ルール型ボットの JSON がオブジェクトではありません")
    if "rules" in doc and not isinstance(doc["rules"], list):
        raise RuleBotError("ルール型ボットの rules がリストではありません")
    errs = validate_rule_bot(doc)
    if errs:
        raise RuleBotError("ルール型ボットの JSON が契約の形式に適合しません", errs)
    if doc["game"] != GAME:
        raise RuleBotError(f"ルール型ボットのゲームが {GAME} ではありません: {doc['game']!r}")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _value(var, observation):
    if var == "my_unit_count":
        units = observation.get("my_units")
        return len(units) if isinstance(units, list) else None
    if var == "enemy_count":
        units = observation.get("enemy_units")
        return len(units) if isinstance(units, list) else None
    return observation.get(var)


def _holds(when, observation):
    if when == "always":
        return True
    for c in when["all"]:
        v = _value(c["var"], observation)
        if not _num(v) or not _OPS[c["op"]](v, c["value"]):
            return False
    return True


def _width(observation, catalog):
    for src in (observation, catalog):
        m = src.get("map") if isinstance(src, dict) else None
        w = m.get("width") if isinstance(m, dict) else None
        if isinstance(w, int) and not isinstance(w, bool) and w > 0:
            return w
    return None


def _for_side(action, observation, catalog):
    """ルールの行動を観測の陣営から見た座標の新しい辞書にする(後手なら build・deploy の x を反転)。"""
    action = copy.deepcopy(action)
    if observation.get("player") == 1 and action["action"] in _MIRRORED:
        width = _width(observation, catalog)
        if width is not None:
            action["x"] = width - 1 - action["x"]
    return action


class RuleBot:
    def __init__(self, doc, catalog=None, name="rule"):
        _validate(doc)
        self._rules = copy.deepcopy(doc["rules"])
        self._catalog = copy.deepcopy(catalog)
        self.name = name

    @classmethod
    def from_text(cls, text, catalog=None, name="rule"):
        """日本語ルール文から作る。RuleTextError はそのまま伝える。"""
        return cls(parse_rules_ja(text), catalog=catalog, name=name)

    def decide(self, observation):
        observation = observation if isinstance(observation, dict) else {}
        catalog = fit_to_board(self._catalog, observation)
        for r in self._rules:
            if not _holds(r["when"], observation):
                continue
            action = _for_side(r["do"], observation, self._catalog)
            if catalog is not None and not can_execute(action, observation, catalog):
                continue
            return action
        return {"action": "wait"}

    def __repr__(self):
        return f"RuleBot(name={self.name!r}, rules={len(self._rules)})"
