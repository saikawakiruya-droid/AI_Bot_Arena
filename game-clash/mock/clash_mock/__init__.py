"""クラクラ型(タワーストラテジー)エンジンのモック(arena-interface 準拠のダミー)。"""
from .engine import ClashArena, Scenario, SCENARIOS, run_match, MatchResult, catalog

__all__ = ["ClashArena", "Scenario", "SCENARIOS", "run_match", "MatchResult", "catalog"]
