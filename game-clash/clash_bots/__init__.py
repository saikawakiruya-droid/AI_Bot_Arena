"""クラクラ型の本物のエンジン向けのボット(スクリプト型・ルール型・既定のボット)。"""
from .feasibility import can_execute
from .script_bot import ScriptBot

__all__ = ["ScriptBot", "can_execute"]
