"""にゃんこ型エンジンのモック(arena-interface 準拠のダミー)。"""
from .engine import Match, MockArena, Scenario, SCENARIOS, run_match, MatchResult, catalog

__all__ = ["Match", "MockArena", "Scenario", "SCENARIOS", "run_match", "MatchResult", "catalog"]
