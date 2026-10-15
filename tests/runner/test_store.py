import dataclasses
import sqlite3
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from helpers import temp_dir

from arena_runner.errors import ConfigError, StoreError
from arena_runner.settings import SandboxSettings
from arena_runner.store import EvaluationRow, EvaluationSummary, Store, VersionInfo
from arena_runner.types import BotRef, MatchRecord, MatchSpec, SeatStats

RUSH = BotRef("builtin", "rush", 1)


@dataclasses.dataclass(frozen=True)
class _Rule:          # 判定の規則の代わり(Evaluator の DecisionRule と同じ形の値)
    min_holdout_pairs: int = 20
    z: float = 1.96


@dataclasses.dataclass(frozen=True)
class _Decision:      # 判定の代わり(Evaluator の Decision と同じ属性を持つ)
    verdict: str
    reasons_ja: list
    rule: _Rule = _Rule()
    dev: object = None
    holdout: object = None
    before_metrics: object = None
    after_metrics: object = None


def _record(index, split, seats, replay="replays/x.json", winner=0, stats=None):
    spec = MatchSpec(index=index, game="battlecats", scenario="basic", seed=100 + index, seats=seats,
                     split=split, pair_key=f"{seats[1]}|basic|{100 + index}|0")
    s0 = stats or SeatStats(actions=3, invalid=1, spent=50, damage_dealt=10, damage_taken=4,
                            anomalies=1, anomaly_kinds={"timeout": 1})
    return MatchRecord(spec=spec, winner=winner, ticks=100 + index, seats=(s0, SeatStats()),
                       rules_fingerprint="fp", replay_path=replay, engine_error=None)


class StoreTestBase(unittest.TestCase):
    def setUp(self):
        self.dir = temp_dir(self)
        self.path = self.dir / "data" / "runner.sqlite"
        self.store = self.open()

    def open(self, **kw):
        store = Store(self.path, **kw)
        self.addCleanup(store.close)
        return store

    def reopen(self):
        self.store.close()
        self.store = self.open()
        return self.store

    def compare(self, before, after, records=None, verdict="adopt", condition_set_id="battlecats-v1"):
        ev = EvaluationRow(kind="compare", game="battlecats", condition_set_id=condition_set_id,
                           uses_holdout=True, limits={"max_matches": 500}, fingerprints={"basic": "fp"},
                           truncated=False, before=before, after=after)
        records = records if records is not None else [_record(0, "dev", (after, RUSH))]
        dec = _Decision(verdict, ["理由1", "理由2"])
        eid = self.store.save_evaluation(ev, records, dec)
        return eid, self.store.decision_id(eid)


class VersionTests(StoreTestBase):
    def test_sequential_versions_with_hash_parent_note(self):
        r1, new1 = self.store.register_version("my_bot", "print(1)\n", None, "最初")
        r2, new2 = self.store.register_version("my_bot", "print(2)\n", 1, "改良")
        self.assertEqual((r1, new1), (BotRef("script", "my_bot", 1), True))
        self.assertEqual((r2, new2), (BotRef("script", "my_bot", 2), True))
        vs = self.store.list_versions("my_bot")
        self.assertEqual([v.ref for v in vs], [r1, r2])
        self.assertIsInstance(vs[0], VersionInfo)
        self.assertEqual(vs[1].parent, 1)
        self.assertEqual(vs[1].note, "改良")
        self.assertEqual(len(vs[0].sha256), 64)
        self.assertNotEqual(vs[0].sha256, vs[1].sha256)
        self.assertTrue(vs[0].created_at)
        self.assertEqual(self.store.get_source(r2), "print(2)\n")

    def test_versions_are_per_bot(self):
        self.store.register_version("a", "x=1", None, "")
        ref, _ = self.store.register_version("b", "x=2", None, "")
        self.assertEqual(ref.version, 1)

    def test_same_source_returns_existing_version(self):
        r1, _ = self.store.register_version("my_bot", "print(1)\n", None, "")
        self.store.register_version("my_bot", "print(2)\n", 1, "")
        again, new = self.store.register_version("my_bot", "print(1)\n", 2, "別のメモ")
        self.assertEqual((again, new), (r1, False))
        self.assertEqual(len(self.store.list_versions("my_bot")), 2)

    def test_too_large_source_is_rejected(self):
        limit = SandboxSettings().max_source_bytes
        with self.assertRaises(ConfigError) as cm:
            self.store.register_version("my_bot", "a" * (limit + 1), None, "")
        self.assertIn(str(limit), str(cm.exception))
        self.assertEqual(self.store.list_versions("my_bot"), [])
        self.store.register_version("my_bot", "a" * limit, None, "")  # ちょうど上限は通る

    def test_source_limit_is_counted_in_utf8_bytes(self):
        store = self.open(max_source_bytes=10)
        with self.assertRaises(ConfigError):
            store.register_version("my_bot", "あああ" + "a" * 2, None, "")  # 11 バイト

    def test_unknown_parent_and_bad_name_are_rejected(self):
        with self.assertRaises(ConfigError):
            self.store.register_version("my_bot", "x", 3, "")
        for bad in ("", "my bot", "a:b", "a@1"):
            with self.subTest(name=bad):
                with self.assertRaises(ConfigError):
                    self.store.register_version(bad, "x", None, "")

    def test_get_source_of_missing_version(self):
        with self.assertRaises(ConfigError):
            self.store.get_source(BotRef("script", "nobody", 1))
        with self.assertRaises(ConfigError):
            self.store.get_source(RUSH)

    def test_has_version(self):
        ref, _ = self.store.register_version("my_bot", "x", None, "")
        self.assertTrue(self.store.has_version(ref))
        self.assertFalse(self.store.has_version(BotRef("script", "my_bot", 2)))
        self.assertFalse(self.store.has_version(BotRef("script", "other", 1)))


class AdoptTests(StoreTestBase):
    def setUp(self):
        super().setUp()
        self.v1, _ = self.store.register_version("my_bot", "v1", None, "")
        self.v2, _ = self.store.register_version("my_bot", "v2", 1, "")

    def test_adopt_only_after_of_adopt_decision(self):
        self.assertIsNone(self.store.adopted("my_bot"))
        _, did = self.compare(self.v1, self.v2, verdict="adopt")
        with self.assertRaises(ConfigError):
            self.store.adopt(self.v1, did)          # 判定の after ではない
        self.store.adopt(self.v2, did)
        self.assertEqual(self.store.adopted("my_bot"), self.v2)

    def test_reject_and_inconclusive_cannot_be_adopted(self):
        for verdict in ("reject", "inconclusive"):
            with self.subTest(verdict=verdict):
                _, did = self.compare(self.v1, self.v2, verdict=verdict)
                with self.assertRaises(ConfigError) as cm:
                    self.store.adopt(self.v2, did)
                self.assertIn(verdict, str(cm.exception))
        self.assertIsNone(self.store.adopted("my_bot"))

    def test_unknown_decision(self):
        with self.assertRaises(ConfigError):
            self.store.adopt(self.v2, 999)

    def test_switch_adopted_version(self):
        _, d1 = self.compare(self.v1, self.v2)
        self.store.adopt(self.v2, d1)
        v3, _ = self.store.register_version("my_bot", "v3", 2, "")
        _, d2 = self.compare(self.v2, v3)
        self.store.adopt(v3, d2)
        self.assertEqual(self.store.adopted("my_bot"), v3)
        self.assertEqual([v.adopted for v in self.store.list_versions("my_bot")], [False, False, True])


class EvaluationTests(StoreTestBase):
    def setUp(self):
        super().setUp()
        self.v1, _ = self.store.register_version("my_bot", "v1", None, "")
        self.v2, _ = self.store.register_version("my_bot", "v2", 1, "")

    def test_history_has_evaluations_and_decisions(self):
        eid, did = self.compare(self.v1, self.v2, verdict="reject")
        tev = EvaluationRow(kind="tournament", game="battlecats", condition_set_id=None, uses_holdout=False,
                            limits={}, fingerprints={"basic": "fp"}, truncated=True)
        tid = self.store.save_evaluation(tev, [_record(0, "free", (self.v1, RUSH))], None)
        self.assertIsNone(self.store.decision_id(tid))
        hist = self.store.history("my_bot")
        self.assertEqual([h.evaluation_id for h in hist], [eid, tid])
        h = hist[0]
        self.assertIsInstance(h, EvaluationSummary)
        self.assertEqual((h.kind, h.game, h.decision_id, h.verdict), ("compare", "battlecats", did, "reject"))
        self.assertEqual((h.before, h.after), (self.v1, self.v2))
        self.assertEqual(h.reasons_ja, ["理由1", "理由2"])
        self.assertEqual(h.matches, 1)
        self.assertFalse(h.adopted)
        self.assertTrue(hist[1].truncated)
        self.assertIsNone(hist[1].verdict)
        self.assertEqual(self.store.history("other_bot"), [])

    def test_decision_keeps_rule_and_metrics(self):
        _, did = self.compare(self.v1, self.v2)
        info = self.store.get_decision(did)
        self.assertEqual(info.rule, {"min_holdout_pairs": 20, "z": 1.96})
        self.assertEqual(info.reasons_ja, ["理由1", "理由2"])
        self.assertEqual((info.before, info.after, info.verdict), (self.v1, self.v2, "adopt"))
        self.assertIn("after_metrics", info.metrics)

    def test_records_round_trip(self):
        recs = [_record(0, "dev", (self.v2, RUSH)), _record(1, "dev", (RUSH, self.v2), winner=None)]
        eid, _ = self.compare(self.v1, self.v2, records=recs)
        self.assertEqual(self.store.load_records(eid), recs)

    def test_holdout_matches_do_not_keep_replay_path(self):
        recs = [_record(0, "dev", (self.v2, RUSH), replay="r/dev.json"),
                _record(1, "holdout", (self.v2, RUSH), replay="r/holdout.json")]
        eid, _ = self.compare(self.v1, self.v2, records=recs)
        back = self.store.load_records(eid)
        self.assertEqual(back[0].replay_path, "r/dev.json")
        self.assertIsNone(back[1].replay_path)
        raw = sqlite3.connect(self.path)
        self.addCleanup(raw.close)
        rows = raw.execute("SELECT replay_path FROM matches WHERE split = 'holdout'").fetchall()
        self.assertEqual(rows, [(None,)])
        self.assertNotIn("holdout.json", str(raw.execute("SELECT * FROM matches").fetchall()))

    def test_holdout_usage_count(self):
        self.assertEqual(self.store.holdout_usage_count("battlecats-v1"), 0)
        self.compare(self.v1, self.v2)
        self.compare(self.v1, self.v2)
        self.compare(self.v1, self.v2, condition_set_id="clash-v1")
        tev = EvaluationRow(kind="tournament", game="battlecats", condition_set_id="battlecats-v1",
                            uses_holdout=False, limits={}, fingerprints={}, truncated=False)
        self.store.save_evaluation(tev, [], None)
        self.assertEqual(self.store.holdout_usage_count("battlecats-v1"), 2)
        self.assertEqual(self.store.holdout_usage_count("clash-v1"), 1)

    def test_failed_write_leaves_nothing(self):
        bad = _record(1, "dev", (self.v2, RUSH), stats=SeatStats(anomaly_kinds={"timeout": object()}))
        with self.assertRaises(Exception):
            self.compare(self.v1, self.v2, records=[_record(0, "dev", (self.v2, RUSH)), bad])
        self.reopen()
        self.assertEqual(self.store.history("my_bot"), [])
        raw = sqlite3.connect(self.path)
        self.addCleanup(raw.close)
        for table in ("evaluations", "matches", "decisions"):
            self.assertEqual(raw.execute(f"SELECT COUNT(*) FROM {table}").fetchone(), (0,), table)


class PersistenceTests(StoreTestBase):
    def test_everything_survives_reopen(self):
        v1, _ = self.store.register_version("my_bot", "v1", None, "メモ")
        v2, _ = self.store.register_version("my_bot", "v2", 1, "")
        eid, did = self.compare(v1, v2)
        self.store.adopt(v2, did)
        store = self.reopen()
        self.assertEqual([v.ref for v in store.list_versions("my_bot")], [v1, v2])
        self.assertEqual(store.list_versions("my_bot")[0].note, "メモ")
        self.assertEqual(store.adopted("my_bot"), v2)
        self.assertEqual(store.history("my_bot")[0].evaluation_id, eid)
        self.assertTrue(store.history("my_bot")[0].adopted)
        self.assertEqual(store.holdout_usage_count("battlecats-v1"), 1)
        self.assertEqual(store.register_version("my_bot", "v1", None, "")[1], False)

    def test_schema_version(self):
        raw = sqlite3.connect(self.path)
        self.addCleanup(raw.close)
        self.assertEqual(raw.execute("PRAGMA user_version").fetchone(), (1,))

    def test_broken_file_is_store_error(self):
        p = self.dir / "broken.sqlite"
        p.write_bytes(b"this is not a database" * 50)
        with self.assertRaises(StoreError) as cm:
            Store(p)
        self.assertIn("broken.sqlite", str(cm.exception))

    def test_newer_schema_is_store_error(self):
        p = self.dir / "future.sqlite"
        raw = sqlite3.connect(p)
        raw.execute("PRAGMA user_version = 99")
        raw.commit()
        raw.close()
        with self.assertRaises(StoreError):
            Store(p)


if __name__ == "__main__":
    unittest.main()
