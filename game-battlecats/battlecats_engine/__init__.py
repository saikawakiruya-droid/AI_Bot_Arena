"""にゃんこ型エンジン(本物)。公開名と使い方はモック(battlecats_mock)と同じ。"""
from .arena import Arena
from .match import Match, MatchResult, run_match
from .rules import SCENARIOS, Scenario, catalog

__all__ = ["Match", "Arena", "Scenario", "SCENARIOS", "run_match", "MatchResult", "catalog"]
