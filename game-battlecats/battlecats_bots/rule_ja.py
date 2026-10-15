"""日本語ルール文と契約のルールJSONの相互変換。

1行 = 1ルール。形は「<条件>なら<行動>」。空行と「#」で始まる行は無視し、前後の空白も無視する。
条件は「常に」、または「<変数>が<数><比較語>」を「かつ」でつないだもの。数の後ろの「体」「円」は
省略可能で、数字は半角・全角の0以上の整数。

下の語彙表が唯一の出どころ(変換・逆変換・拒否のメッセージの「使える語」はすべてここから作る)。
各語彙の最初の表記が正準形で、逆変換はそれを使う。式の評価(eval など)は使わない。
"""
import re
from dataclasses import dataclass

from arena_interface import SCHEMA_VERSION
from arena_interface.validate import validate_rule_bot

GAME = "battlecats"

# (契約の値, 日本語の表記(先頭が正準形))
VARIABLES = (
    ("money", ("資金",)),
    ("income", ("収入",)),
    ("tick", ("tick", "経過tick")),
    ("my_base_hp", ("自分の基地HP",)),
    ("enemy_base_hp", ("敵の基地HP",)),
    ("my_unit_count", ("自分のユニット数", "味方の数")),
    ("enemy_count", ("敵の数", "敵ユニット数")),
)
OPERATORS = (
    (">=", ("以上",)),
    (">", ("より多い",)),
    ("<=", ("以下",)),
    ("<", ("未満",)),
    ("==", ("と同じ",)),
    ("!=", ("と違う",)),
)
ACTIONS = (
    ({"action": "spawn", "unit": "swordsman"}, ("剣士を召喚",)),
    ({"action": "spawn", "unit": "shield"}, ("盾兵を召喚",)),
    ({"action": "spawn", "unit": "archer"}, ("弓兵を召喚",)),
    ({"action": "upgrade_income"}, ("収入アップ", "資金強化")),
    ({"action": "wait"}, ("待機",)),
)
ALWAYS = "常に"
AND = "かつ"
THEN = "なら"
SUBJECT = "が"
COUNTERS = ("体", "円")
COMMENT = "#"

_VAR_BY_JA = {ja: v for v, jas in VARIABLES for ja in jas}
_OP_BY_JA = {ja: o for o, jas in OPERATORS for ja in jas}
_ACT_BY_JA = {ja: a for a, jas in ACTIONS for ja in jas}
_VAR_JA = {v: jas[0] for v, jas in VARIABLES}
_OP_JA = {o: jas[0] for o, jas in OPERATORS}

_NUMBER = re.compile("([0-9０-９]+)[" + "".join(COUNTERS) + "]?")
_LEADING_NUMBER = re.compile("[0-9０-９]+[" + "".join(COUNTERS) + "]?")
_TO_HALF = str.maketrans("０１２３４５６７８９", "0123456789")

_ALLOWED = {
    "variable": tuple(_VAR_BY_JA),
    "operator": tuple(_OP_BY_JA),
    "action": tuple(_ACT_BY_JA),
    "number": ("0以上の整数(半角・全角。後ろに「体」「円」を付けてよい)",),
    "syntax": (f"<条件>{THEN}<行動>", f"<変数>{SUBJECT}<数><比較>", ALWAYS),
}
_KIND_JA = {"variable": "変数", "operator": "比較", "action": "行動", "number": "数", "syntax": "書き方"}


@dataclass(frozen=True)
class RuleTextIssue:
    line_no: int
    line: str
    term: str
    kind: str  # "variable" | "operator" | "action" | "number" | "syntax"
    allowed: tuple

    def message(self):
        kind = _KIND_JA[self.kind]
        if self.kind == "syntax":
            what = f"「{self.term}」は書き方が正しくありません"
        elif self.kind == "number":
            what = f"「{self.term}」は数ではありません" if self.term else "数がありません"
        else:
            what = f"「{self.term}」は使えない{kind}です"
        return f"{self.line_no}行目「{self.line}」: {what}。使える{kind}: {'、'.join(self.allowed)}"


class RuleTextError(ValueError):
    """ルール文の拒否。issues に全問題を持ち、str() は全問題の日本語メッセージ(1行に1件)。"""

    def __init__(self, issues):
        self.issues = list(issues)
        super().__init__("\n".join(i.message() for i in self.issues))


def _issue(line_no, line, term, kind):
    return RuleTextIssue(line_no, line, term, kind, _ALLOWED[kind])


def _parse_condition(term, line_no, line, issues):
    """「<変数>が<数><比較>」を契約の条件にする。問題があれば issues に足して None。"""
    if SUBJECT not in term:
        issues.append(_issue(line_no, line, term, "syntax"))
        return None
    name, rest = (s.strip() for s in term.split(SUBJECT, 1))
    found = []
    var = _VAR_BY_JA.get(name)
    if var is None:
        found.append(_issue(line_no, line, name, "variable"))
    op_ja = next((o for o in _OP_BY_JA if rest.endswith(o)), None)
    value = None
    if op_ja is not None:
        value_str = rest[: -len(op_ja)].strip()
        m = _NUMBER.fullmatch(value_str)
        if m is None:
            found.append(_issue(line_no, line, value_str, "number"))
        else:
            value = int(m.group(1).translate(_TO_HALF))
    else:
        m = _LEADING_NUMBER.match(rest)
        if m is None:
            found.append(_issue(line_no, line, rest, "number"))
        else:
            found.append(_issue(line_no, line, rest[m.end():].strip(), "operator"))
    if found:
        issues.extend(found)
        return None
    return {"var": var, "op": _OP_BY_JA[op_ja], "value": value}


def _parse_line(line_no, line, issues):
    if THEN not in line:
        issues.append(_issue(line_no, line, line, "syntax"))
        return None
    cond_text, act_text = (s.strip() for s in line.split(THEN, 1))
    n_before = len(issues)
    if cond_text == ALWAYS:
        when = "always"
    else:
        conds = [_parse_condition(t.strip(), line_no, line, issues) for t in cond_text.split(AND)]
        when = {"all": conds}
    act = _ACT_BY_JA.get(act_text)
    if act is None:
        issues.append(_issue(line_no, line, act_text, "action"))
    if len(issues) > n_before:
        return None
    return {"when": when, "do": dict(act)}


def parse_rules_ja(text):
    """ルール文を契約のルールJSON(辞書)にする。問題があれば JSON を出さずに RuleTextError。"""
    rules, issues = [], []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(COMMENT):
            continue
        rule = _parse_line(line_no, line, issues)
        if rule is not None:
            rules.append(rule)
    if issues:
        raise RuleTextError(issues)
    doc = {"schema_version": SCHEMA_VERSION, "game": GAME, "rules": rules}
    errs = validate_rule_bot(doc)
    if errs:  # 語彙表と契約の食い違い(実装の誤り)
        raise ValueError("変換結果が契約のルール型ボットの形式に適合しません: " + "; ".join(errs))
    return doc


def _render_action(do):
    for act, jas in ACTIONS:
        if act == do:
            return jas[0]
    raise ValueError(f"ルール文で表せない行動です: {do!r}")


def render_rules_ja(doc):
    """契約のルールJSONを正準形のルール文にする。契約に適合しない・ルール文で表せない doc は ValueError。"""
    errs = validate_rule_bot(doc)
    if errs:
        raise ValueError("契約のルール型ボットの形式に適合しません: " + "; ".join(errs))
    if doc["game"] != GAME:
        raise ValueError(f"ゲームが {GAME} ではありません: {doc['game']!r}")
    lines = []
    for r in doc["rules"]:
        if r["when"] == "always":
            cond = ALWAYS
        else:
            parts = []
            for c in r["when"]["all"]:
                v = c["value"]
                if not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
                    raise ValueError(f"ルール文で表せない値です(0以上の整数のみ): {v!r}")
                parts.append(f"{_VAR_JA[c['var']]}{SUBJECT}{v}{_OP_JA[c['op']]}")
            cond = AND.join(parts)
        lines.append(f"{cond}{THEN}{_render_action(r['do'])}")
    return "".join(line + "\n" for line in lines)
