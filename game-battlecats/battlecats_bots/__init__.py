"""にゃんこ型のボット(スクリプト型・ルール型・既定のボット)。公開名は各タスクで足す。

契約のパッケージ(arena_interface)を読み込めること(sys.path に arena-interface があること)が前提。
"""
from .feasibility import can_execute
from .presets import PRESETS, make_preset
from .rule_bot import RuleBot, RuleBotError
from .rule_ja import RuleTextError, RuleTextIssue, parse_rules_ja, render_rules_ja
from .script_bot import ScriptBot

__all__ = ["ScriptBot", "can_execute", "parse_rules_ja", "render_rules_ja", "RuleTextError", "RuleTextIssue", "RuleBot", "RuleBotError", "PRESETS", "make_preset"]
