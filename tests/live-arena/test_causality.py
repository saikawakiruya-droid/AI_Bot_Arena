import unittest

import helpers  # noqa: F401  (sys.path の設定)
import live_arena  # noqa: F401
from live_arena.causality import CausalityIndex


def ev(kind, cause=None, **kw):
    e = {"tick": 5, "event": kind, **kw}
    if cause is not None:
        e["cause"] = cause
    return e


class CausalityTests(unittest.TestCase):
    def setUp(self):
        self.idx = CausalityIndex()
        self.idx.register(0, "t0p0")
        self.idx.register(1, "t0p1")
        self.idx.register(2, "t5p0")

    def test_event_during_decision_goes_to_current_decision(self):
        e = ev("spawn", {"action_seq": 2, "unit_id": 4}, player=0, unit="archer", id=4)
        self.assertEqual(self.idx.attribute(e, "t5p0"), "t5p0")
        # 由来の無い・未登録のイベントでも、判断の処理中なら判断へ
        self.assertEqual(self.idx.attribute(ev("invalid_action", player=0, reason="bad_params"), "t5p0"), "t5p0")
        self.assertEqual(self.idx.attribute(ev("bot_error", {"action_seq": 9}, player=1, error="x"), "t5p1"), "t5p1")

    def test_later_tick_event_follows_action_seq(self):
        e = ev("base_hit", {"action_seq": 1, "unit_id": 3}, player=1, target_player=0, damage=5, hp=95)
        self.assertEqual(self.idx.attribute(e, None), "t0p1")
        e = ev("hit", {"action_seq": 0, "building_id": 2}, player=0, target_player=1, damage=3, target_id=8)
        self.assertEqual(self.idx.attribute(e, None), "t0p0")

    def test_non_action_events(self):
        self.assertIsNone(self.idx.attribute(ev("match_end", {"action_seq": None}, winner=0, ticks=9), None))
        self.assertIsNone(self.idx.attribute(ev("hit", None, player=0), None))          # cause なし
        self.assertIsNone(self.idx.attribute(ev("hit", {"action_seq": 99}, player=0), None))  # 未登録
        self.assertIsNone(self.idx.attribute(ev("hit", "broken", player=0), None))      # 形が壊れている

    def test_decision_for(self):
        self.assertEqual(self.idx.decision_for(2), "t5p0")
        self.assertIsNone(self.idx.decision_for(42))
        self.assertIsNone(self.idx.decision_for(None))

    def test_register_overwrite_rejected(self):
        self.idx.register(0, "t0p0")  # 同じ組は何度でもよい
        with self.assertRaises(ValueError):
            self.idx.register(0, "t10p0")

    def test_register_validates_seq(self):
        with self.assertRaises(ValueError):
            self.idx.register(-1, "x")
        with self.assertRaises(ValueError):
            self.idx.register(True, "x")


if __name__ == "__main__":
    unittest.main()
