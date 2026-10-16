"""既存の公開名(検証関数・定数・リプレイ・HTTPクライアント・版)が補強前と同じ名前・引数で import できる。"""
import inspect
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "arena-interface"))

import arena_interface  # noqa: E402
from arena_interface import http_client, replay, validate  # noqa: E402

SIGNATURES = {
    validate: {
        "validate_observation": "(obs, game='battlecats')",
        "validate_operator_notes": "(notes)",
        "validate_spawn_cooldowns": "(value, game='battlecats')",
        "validate_trained_units": "(value, game='clash')",
        "validate_training": "(value, game='clash')",
        "validate_obstacles": "(value)",
        "validate_summary_metrics": "(sm, game='battlecats')",
        "validate_cause": "(cause)",
        "validate_action": "(action, game='battlecats')",
        "validate_event": "(ev, game='battlecats')",
        "validate_state": "(st, game='battlecats')",
        "validate_summary": "(sm, game='battlecats')",
        "validate_replay_line": "(line, game=None)",
        "validate_replay": "(lines)",
        "validate_rule_bot": "(doc)",
        "assert_valid": "(errors)",
    },
    replay: {
        "build_replay": "(game, seed, events, states, summary, extra_header=None)",
        "write_jsonl": "(path, lines)",
        "read_jsonl": "(path)",
    },
    http_client: {
        "HttpBot": "(url, timeout=2.0, allow_remote=False)",
        "AgentHttpError": "(code)",
    },
}
CONSTANTS = ("GAMES", "UNITS", "BUILDINGS", "BUILDABLE", "ACTIONS", "INVALID_REASONS", "EVENTS", "COMMON_EVENTS",
             "RULE_VARS", "RULE_OPS", "NOTE_MAX_LEN", "END_REASONS", "SUMMARY_PAIR_INTS",
             "UNIT_STAT_KEYS")


class PublicApiTests(unittest.TestCase):
    def test_signatures(self):
        for mod, names in SIGNATURES.items():
            for name, sig in names.items():
                self.assertEqual(str(inspect.signature(getattr(mod, name))), sig, f"{mod.__name__}.{name}")

    def test_constants(self):
        for name in CONSTANTS:
            self.assertTrue(hasattr(validate, name), name)
        self.assertEqual(http_client.MAX_BODY, 65536)
        self.assertEqual(arena_interface.SCHEMA_VERSION, "0.3")
        self.assertEqual(validate.SCHEMA_VERSION, "0.3")
        self.assertTrue(issubclass(http_client.AgentHttpError, RuntimeError))


if __name__ == "__main__":
    unittest.main()
