"""にゃんこ型エンジンのモック(arena-interface 準拠のダミー)。"""
from .engine import MockArena, Scenario, SCENARIOS, run_match, MatchResult

__all__ = ["MockArena", "Scenario", "SCENARIOS", "run_match", "MatchResult"]
