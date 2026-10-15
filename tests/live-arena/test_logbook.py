import json
import threading
import unittest

import helpers  # noqa: F401  (sys.path の設定)
import live_arena  # noqa: F401
from live_arena.logbook import LOG_KINDS, LogBook, LogEntry


def fill(book, n):
    return [book.append("event", i, i % 2, f"e{i}", None, {"event": {"tick": i, "event": "spawn"}})
            for i in range(n)]


class LogBookTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(LOG_KINDS, ("decision", "event", "intervention", "agent", "system"))

    def test_seq_starts_at_one_and_has_no_gaps(self):
        book = LogBook()
        self.assertEqual(book.last_seq(), 0)
        entries = fill(book, 5)
        self.assertEqual([e.seq for e in entries], [1, 2, 3, 4, 5])
        self.assertEqual([e.seq for e in book.entries()], [1, 2, 3, 4, 5])
        self.assertEqual(book.last_seq(), 5)

    def test_entry_fields(self):
        book = LogBook()
        e = book.append("decision", 10, 0, "tick 10 先手: 待機(エージェント)", "t10p0", {"decided_by": "agent"})
        self.assertIsInstance(e, LogEntry)
        self.assertEqual((e.kind, e.tick, e.player, e.decision_id), ("decision", 10, 0, "t10p0"))
        self.assertEqual(e.data, {"decided_by": "agent"})
        with self.assertRaises(Exception):
            e.seq = 3  # frozen

    def test_interventions_and_system_entries(self):
        book = LogBook()
        a = book.append("intervention", 3, 1, "後手の操作者を変更", None, {"type": "operator", "operator": "human"})
        b = book.append("system", 0, None, "試合開始", None, {"type": "match_start"})
        self.assertEqual(a.data["type"], "operator")
        self.assertIsNone(b.player)

    def test_unknown_kind_rejected(self):
        book = LogBook()
        with self.assertRaises(ValueError):
            book.append("chat", 0, None, "x", None, {})
        self.assertEqual(book.last_seq(), 0)

    def test_data_is_copied(self):
        book = LogBook()
        d = {"type": "pause"}
        e = book.append("intervention", 0, None, "一時停止", None, d)
        d["type"] = "changed"
        self.assertEqual(e.data["type"], "pause")

    def test_to_dict_is_json_line(self):
        book = LogBook()
        e = book.append("event", 7, None, "試合が終わりました", None,
                        {"event": {"tick": 7, "event": "match_end", "winner": None, "ticks": 7,
                                   "cause": {"action_seq": None}}})
        d = e.to_dict()
        self.assertEqual(set(d), {"seq", "kind", "tick", "player", "text", "decision_id", "data"})
        self.assertIsNone(d["decision_id"])
        self.assertEqual(json.loads(json.dumps(d, ensure_ascii=False)), d)

    def test_since(self):
        book = LogBook()
        fill(book, 6)
        self.assertEqual([e.seq for e in book.since(0)], [1, 2, 3, 4, 5, 6])
        self.assertEqual([e.seq for e in book.since(4)], [5, 6])
        self.assertEqual(book.since(6), [])
        self.assertEqual(book.since(99), [])
        self.assertEqual([e.seq for e in book.since(-3)], [1, 2, 3, 4, 5, 6])

    def test_subscriber_called_on_append(self):
        book = LogBook()
        got = []

        def sub(entry):
            # 追記と同時に呼ばれ、その時点で履歴にも入っている
            got.append((entry.seq, book.last_seq()))
        book.subscribe(sub)
        fill(book, 3)
        self.assertEqual(got, [(1, 1), (2, 2), (3, 3)])
        book.unsubscribe(sub)
        fill(book, 1)
        self.assertEqual(len(got), 3)

    def test_failing_subscriber_does_not_break_append(self):
        book = LogBook()
        got = []

        def bad(entry):
            raise RuntimeError("boom")
        book.subscribe(bad)
        book.subscribe(got.append)
        fill(book, 2)
        self.assertEqual([e.seq for e in got], [1, 2])
        self.assertEqual(book.last_seq(), 2)

    def test_concurrent_reads_while_appending(self):
        book = LogBook()
        n = 3000
        errors = []
        stop = threading.Event()

        def reader():
            try:
                last = 0
                while not stop.is_set():
                    new = book.since(last)
                    seqs = [e.seq for e in new]
                    if seqs and seqs != list(range(last + 1, last + 1 + len(seqs))):
                        errors.append(("gap", last, seqs[:3]))
                        return
                    if seqs:
                        last = seqs[-1]
                    all_seqs = [e.seq for e in book.entries()]
                    if all_seqs != list(range(1, len(all_seqs) + 1)):
                        errors.append(("entries", all_seqs[:3]))
                        return
            except Exception as e:  # pragma: no cover - 失敗時の記録
                errors.append(e)

        readers = [threading.Thread(target=reader) for _ in range(3)]
        for t in readers:
            t.start()
        fill(book, n)
        stop.set()
        for t in readers:
            t.join(5)
        self.assertEqual(errors, [])
        self.assertEqual(book.last_seq(), n)
        self.assertEqual([e.seq for e in book.since(n - 2)], [n - 1, n])


if __name__ == "__main__":
    unittest.main()
