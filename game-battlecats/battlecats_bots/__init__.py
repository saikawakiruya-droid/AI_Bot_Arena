"""にゃんこ型のボット(スクリプト型・ルール型・既定のボット)。公開名は各タスクで足す。

契約のパッケージ(arena_interface)を読み込めること(sys.path に arena-interface があること)が前提。
"""
from .feasibility import can_execute
from .script_bot import ScriptBot

__all__ = ["ScriptBot", "can_execute"]
