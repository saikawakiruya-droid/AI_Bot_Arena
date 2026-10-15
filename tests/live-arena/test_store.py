"""試合ログ(match_log.jsonl)とリプレイ(replay.jsonl)の保存(Store)のテスト(9.1〜9.4)。"""
import json
import pathlib
import queue
import tempfile
import unittest

import helpers
from helpers import drive_session
from arena_interface import SCHEMA_VERSION
from arena_interface.validate import validate_replay
from live_arena.clock import FakeClock
from live_arena.config import parse_match_config
from live_arena.games import get_live_game
from live_arena.logbook import LogBook
from live_arena.session import ArenaSession
from live_arena.store import SavedPaths, save_match

SPAWN = {"action": "spawn", "unit": "swordsman"}


def read(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def export_of(test, game="battlecats", scenario="short", abort_at=None):
    cfg = parse_match_config({"game": game, "scenario": scenario, "seed": 7, "speed": "max"})
    inbox = queue.Queue()
    s = ArenaSession(cfg, get_live_game(game), FakeClock(), LogBook(), inbox.put)
    test.addCleanup(s.close)
    s.reserve(0, SPAWN if game == "battlecats" else {"action": "wait"})   # 人間が関与した判断を1つ作る
    s.add_note(1, "様子を見て")
    if abort_at is not None:
        while s.tick < abort_at:
            if s.at_decision_point() and not s.decision_open():
                s.open_decision_point(0.0)
            while s.decision_open() and not s.try_resolve(0.0):
                s.handle_reply(inbox.get(timeout=5), 0.0)
            s.advance_tick()
        s.end()
        s.finish()
    else:
        drive_session(s, inbox)
    return s.export()


class SaveMatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = pathlib.Path(tmp.name) / "runs"

    def test_writes_log_and_replay(self):
        for game in ("battlecats", "clash"):
            with self.subTest(game=game):
                export = export_of(self, game)
                saved = save_match(self.out, export, f"20261015-120000-{game}")
                self.assertIsInstance(saved, SavedPaths)
                self.assertEqual(saved.folder.name, f"20261015-120000-{game}_{game}_short_s7")
                self.assertEqual((saved.log.name, saved.replay.name), ("match_log.jsonl", "replay.jsonl"))
                self.assertEqual(saved.log.parent, saved.folder)
                lines = read(saved.log)
                head, body, foot = lines[0], lines[1:-1], lines[-1]
                self.assertEqual((head["type"], head["kind"], head["log_version"], head["schema_version"]),
                                 ("header", "live_arena_log", 1, SCHEMA_VERSION))
                self.assertEqual((head["game"], head["scenario"], head["seed"]), (game, "short", 7))
                self.assertEqual(head["config"], export.config.to_dict())
                self.assertEqual([b["type"] for b in body], ["entry"] * len(export.entries))
                self.assertEqual([b["seq"] for b in body], list(range(1, len(export.entries) + 1)))
                self.assertEqual({b["kind"] for b in body} >= {"decision", "event", "intervention", "agent", "system"},
                                 True)
                self.assertEqual(foot["type"], "footer")
                self.assertEqual(foot["summary"], export.result.summary)
                self.assertFalse(foot["aborted"])
                decisions = [b for b in body if b["kind"] == "decision"]
                self.assertEqual(foot["decisions"], {"total": len(decisions), "human_involved": 1})
                replay = read(saved.replay)
                self.assertEqual(validate_replay(replay), [])
                self.assertEqual(replay, json.loads(json.dumps(export.result.replay(), ensure_ascii=False)))

    def test_decisions_and_events_are_machine_readable(self):
        saved = save_match(self.out, export_of(self), "label")
        body = read(saved.log)[1:-1]
        decisions = [b for b in body if b["kind"] == "decision"]
        human = [d for d in decisions if d["data"]["human_involved"]]
        self.assertEqual([(d["decision_id"], d["data"]["decided_by"]) for d in human], [("t0p0", "human")])
        self.assertTrue(all(d["data"]["decided_by"] == "agent" for d in decisions if d not in human))
        events = [b for b in body if b["kind"] == "event"]
        self.assertTrue(all("decision_id" in e for e in events))
        spawn = next(e for e in events if e["data"]["event"]["event"] == "spawn")
        self.assertEqual(spawn["decision_id"], "t0p0")
        end = next(e for e in events if e["data"]["event"]["event"] == "match_end")
        self.assertIsNone(end["decision_id"])
        note = next(b for b in body if b["kind"] == "intervention" and b["data"]["type"] == "note")
        self.assertEqual((note["player"], note["data"]["text"]), (1, "様子を見て"))

    def test_aborted_match(self):
        saved = save_match(self.out, export_of(self, scenario="basic", abort_at=12), "label")
        foot = read(saved.log)[-1]
        self.assertTrue(foot["aborted"])
        self.assertEqual(foot["summary"]["ticks"], 12)
        self.assertEqual(validate_replay(read(saved.replay)), [])

    def test_no_local_absolute_path(self):
        saved = save_match(self.out, export_of(self), "label")
        for path in (saved.log, saved.replay):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(str(self.out), text)
            self.assertNotIn(str(self.out.parent), text)
            self.assertNotIn(json.dumps(str(self.out))[1:-1], text)
            self.assertNotIn(pathlib.Path.home().name, text)

    def test_same_label_does_not_overwrite(self):
        export = export_of(self)
        a = save_match(self.out, export, "label")
        b = save_match(self.out, export, "label")
        self.assertNotEqual(a.folder, b.folder)
        self.assertTrue(a.log.exists() and b.log.exists())

    def test_unwritable_destination_raises(self):
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self.out.write_text("ファイル", encoding="utf-8")   # 保存先がファイル
        with self.assertRaises(OSError):
            save_match(self.out, export_of(self), "label")


if __name__ == "__main__":
    unittest.main()
