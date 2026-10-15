import dataclasses
import unittest

import helpers  # noqa: F401  (sys.path の設定)

import battlecats_mock
import clash_mock

from arena_runner.recorder import SeatRecorder
from arena_runner.types import SeatStats


class KindError(Exception):
    """サンドボックスの異常を模した例外(kind を持つ)。"""

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


class ScriptBot:
    """呼ばれるたびに決まった列から順に返す。例外のインスタンスなら送出する。"""

    def __init__(self, script):
        self.script = script
        self.i = 0
        self.results = []
        self.events = []

    def decide(self, obs):
        item = self.script[self.i % len(self.script)]
        self.i += 1
        if isinstance(item, BaseException):
            raise item
        return dict(item)

    def on_action_result(self, result):
        self.results.append(result)

    def on_events(self, events):
        self.events.extend(events)


class WaitBot:
    def decide(self, obs):
        return {"action": "wait"}


BATTLECATS_SCRIPT = [
    {"action": "spawn", "unit": "swordsman"},
    {"action": "spawn", "unit": "archer"},          # 資金不足で無効になることがある
    {"action": "upgrade_income"},
    {"action": "fly"},                              # 無効(未知の行動)
    KindError("timeout"),
    ValueError("boom"),
    KindError("garbage"),
    KindError("strange"),                           # 未知の種類は error
    {"action": "spawn", "unit": "shield"},
    {"action": "wait"},
]

CLASH_SCRIPT = [
    {"action": "train", "unit": "soldier"},
    {"action": "deploy", "unit": "soldier", "x": 15, "y": 6},
    {"action": "build", "building": "mine", "x": 3, "y": 2},
    {"action": "build", "building": "tower", "x": 3, "y": 2},   # 2回目以降は occupied
    KindError("oversize"),
    RuntimeError("bad"),
    {"action": "deploy", "unit": "archer", "x": 0, "y": 0},     # 訓練済みがいなければ無効
    {"action": "wait"},
]


def spent_from_log(game, actions, player, catalog):
    total = 0
    for a in actions:
        if a["player"] != player or not a["valid"]:
            continue
        act = a["action"]
        name = act["action"]
        if game == "battlecats":
            if name == "spawn":
                total += catalog["units"][act["unit"]]["cost"]
            elif name == "upgrade_income":
                total += catalog["upgrade_income"]["cost"]
        else:
            if name == "build":
                total += catalog["buildings"][act["building"]]["cost"]
            elif name == "train":
                total += catalog["units"][act["unit"]]["train_cost"]
    return total


class RecorderTests(unittest.TestCase):
    def _run(self, mod, game, script, seat):
        inner = ScriptBot(script)
        rec = SeatRecorder(inner)
        bots = (rec, WaitBot()) if seat == 0 else (WaitBot(), rec)
        res = mod.run_match(bots, dataclasses.replace(mod.SCENARIOS["basic"], seed=3))
        return inner, rec, res

    def test_counts_match_engine_action_log(self):
        for game, mod, script in (("battlecats", battlecats_mock, BATTLECATS_SCRIPT),
                                  ("clash", clash_mock, CLASH_SCRIPT)):
            for seat in (0, 1):
                with self.subTest(game=game, seat=seat):
                    inner, rec, res = self._run(mod, game, script, seat)
                    mine = [a for a in res.actions if a["player"] == seat]
                    st = rec.stats(damage_dealt=12, damage_taken=34)
                    self.assertIsInstance(st, SeatStats)
                    self.assertEqual(st.actions, len(mine))
                    self.assertEqual(st.invalid, sum(not a["valid"] for a in mine))
                    self.assertGreater(st.invalid, 0)
                    expect_spent = spent_from_log(game, res.actions, seat, mod.catalog("basic"))
                    self.assertGreater(expect_spent, 0)
                    self.assertEqual(st.spent, expect_spent)
                    self.assertEqual((st.damage_dealt, st.damage_taken), (12, 34))

    def test_exceptions_are_counted_by_kind_and_become_wait(self):
        inner, rec, res = self._run(battlecats_mock, "battlecats", BATTLECATS_SCRIPT, 0)
        st = rec.stats(0, 0)
        errors = [e for e in res.events if e["event"] == "bot_error" and e["player"] == 0]
        self.assertEqual(st.anomalies, len(errors))
        self.assertEqual(sum(st.anomaly_kinds.values()), st.anomalies)
        n_cycles = inner.i // len(BATTLECATS_SCRIPT)
        rest = inner.i % len(BATTLECATS_SCRIPT)
        def count(pred):
            per = sum(1 for x in BATTLECATS_SCRIPT if pred(x))
            return per * n_cycles + sum(1 for x in BATTLECATS_SCRIPT[:rest] if pred(x))
        self.assertEqual(st.anomaly_kinds.get("timeout", 0),
                         count(lambda x: isinstance(x, KindError) and x.kind == "timeout"))
        self.assertEqual(st.anomaly_kinds.get("garbage", 0),
                         count(lambda x: isinstance(x, KindError) and x.kind == "garbage"))
        # ValueError と未知の種類は error
        self.assertEqual(st.anomaly_kinds.get("error", 0),
                         count(lambda x: isinstance(x, ValueError) or (isinstance(x, KindError) and x.kind == "strange")))
        self.assertNotIn("strange", st.anomaly_kinds)
        # エンジンに伝わり待機になる(異常は無効な行動としては数えない)
        waits_after_error = [r for r in inner.results if r["action"] == {"action": "wait"}
                             and any(ev["event"] == "bot_error" for ev in r["events"])]
        self.assertEqual(len(waits_after_error), len(errors))
        self.assertTrue(all(r["valid"] for r in waits_after_error))

    def test_exception_propagates_unchanged(self):
        err = KindError("halted")
        rec = SeatRecorder(ScriptBot([err]))
        with self.assertRaises(KindError) as cm:
            rec.decide({})
        self.assertIs(cm.exception, err)
        self.assertEqual(rec.stats(0, 0).anomaly_kinds, {"halted": 1})

    def test_hooks_are_forwarded_to_inner(self):
        inner, rec, res = self._run(battlecats_mock, "battlecats", BATTLECATS_SCRIPT, 1)
        self.assertEqual(len(inner.results), len([a for a in res.actions if a["player"] == 1]))
        self.assertTrue(inner.events)

    def test_inner_without_hooks(self):
        rec = SeatRecorder(WaitBot())
        res = battlecats_mock.run_match((rec, WaitBot()), "short")
        self.assertEqual(rec.stats(0, 0).actions, len([a for a in res.actions if a["player"] == 0]))
        self.assertEqual(rec.stats(0, 0).spent, 0)
        self.assertEqual(rec.stats(0, 0).anomaly_kinds, {})

    def test_spent_ignores_money_increase(self):
        rec = SeatRecorder(WaitBot())
        rec.on_action_result({"valid": True, "money_before": 100, "money_after": 150})
        rec.on_action_result({"valid": False, "money_before": 100, "money_after": 100})
        rec.on_action_result({"valid": True, "money_before": 100, "money_after": 40})
        st = rec.stats(0, 0)
        self.assertEqual((st.actions, st.invalid, st.spent), (3, 1, 60))

    def test_stats_snapshot_is_independent(self):
        rec = SeatRecorder(ScriptBot([KindError("timeout")]))
        with self.assertRaises(KindError):
            rec.decide({})
        st = rec.stats(0, 0)
        with self.assertRaises(KindError):
            rec.decide({})
        self.assertEqual(st.anomaly_kinds, {"timeout": 1})


if __name__ == "__main__":
    unittest.main()
