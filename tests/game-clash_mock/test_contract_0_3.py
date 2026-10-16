"""契約 0.3 で建物 barracks が加わっても、モックは自分の表に無い建物として記録して試合を続ける(16.5)。

既存の入力の試合結果(指紋)は変わらない。
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
for p in ("arena-interface", "game-clash/mock", "agent-loop/mock"):
    sys.path.insert(0, str(ROOT / p))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from arena_interface import validate as v  # noqa: E402
from agent_mock import AgentMock, ClashScriptPolicy, RandomPolicy  # noqa: E402
from clash_mock import run_match, Scenario  # noqa: E402
from test_mock import EXPECTED_FINGERPRINTS, fingerprint  # noqa: E402


class Seq:
    def __init__(self, actions):
        self.actions = list(actions)

    def decide(self, obs):
        return self.actions.pop(0) if self.actions else {"action": "wait"}


class BarracksTests(unittest.TestCase):
    def test_contract_accepts_barracks(self):
        self.assertIn("barracks", v.BUILDABLE)

    def test_barracks_recorded_as_unknown_building(self):
        acts = [{"action": "build", "building": "barracks", "x": 2, "y": 1},
                {"action": "build", "building": "mine", "x": 2, "y": 1}]
        r = run_match([Seq(acts), Seq([])], Scenario("probe", seed=1, max_ticks=6))
        inv = [e for e in r.events if e["event"] == "invalid_action"]
        self.assertEqual([(e["player"], e["reason"]) for e in inv], [(0, "unknown_building")])
        built = [e for e in r.events if e["event"] == "build"]
        self.assertEqual([(e["building"], e["x"], e["y"]) for e in built], [("mine", 2, 1)])
        self.assertEqual(r.summary["ticks"], 6)
        self.assertEqual(v.validate_replay(r.replay()), [])

    def test_barracks_with_bad_params_is_still_unknown_building(self):
        r = run_match([Seq([{"action": "build", "building": "barracks", "x": "a", "y": 1}]), Seq([])],
                      Scenario("probe", seed=1, max_ticks=3))
        self.assertEqual([e["reason"] for e in r.events if e["event"] == "invalid_action"], ["unknown_building"])


class FingerprintTests(unittest.TestCase):
    def test_existing_results_unchanged(self):
        for (kind, sc), want in EXPECTED_FINGERPRINTS.items():
            if kind == "script":
                bots = [AgentMock(ClashScriptPolicy()), AgentMock(ClashScriptPolicy())]
            else:
                bots = [AgentMock(RandomPolicy("clash", 1)), AgentMock(RandomPolicy("clash", 2))]
            r = run_match(bots, sc)
            self.assertEqual(fingerprint(r), want, (kind, sc))


if __name__ == "__main__":
    unittest.main()
