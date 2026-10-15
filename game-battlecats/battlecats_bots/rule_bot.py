"""契約のルールJSONを上から評価して行動を返すルール型ボット。

- 構築時に契約の validate_rule_bot で検証し、不適合(game が battlecats 以外を含む)なら RuleBotError
- 条件をすべて満たした最初のルールの行動を返す。どれも選ばれなければ待機
- catalog があるとき、条件を満たしても can_execute が偽のルールは飛ばす
- 状態を持たず、返す行動は毎回新しい辞書(同じ観測には常に同じ行動)
"""
import copy
import operator

from arena_interface.validate import validate_rule_bot

from .feasibility import can_execute
from .rule_ja import GAME, parse_rules_ja

_OPS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt, "==": operator.eq, "!=": operator.ne}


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
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not _OPS[c["op"]](v, c["value"]):
            return False
    return True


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
        for r in self._rules:
            if not _holds(r["when"], observation):
                continue
            if self._catalog is not None and not can_execute(r["do"], observation, self._catalog):
                continue
            return copy.deepcopy(r["do"])
        return {"action": "wait"}

    def __repr__(self):
        return f"RuleBot(name={self.name!r}, rules={len(self._rules)})"
