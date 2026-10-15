"""SseBroker のテスト(実際の HTTP 接続は使わず、書き込み先を差し替えて確かめる)。"""
import json
import threading
import time
import unittest

import helpers  # noqa: F401  (sys.path の設定)
from live_arena.broker import HEARTBEAT_SECONDS, STATE_MIN_INTERVAL, SseBroker, format_message, parse_last_event_id
from live_arena.logbook import LogBook


class FakeClock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def add(book, n, start_tick=0):
    return [book.append("event", start_tick + i, 0, f"e{start_tick + i}", None, {"event": {"tick": start_tick + i}})
            for i in range(n)]


def parse(messages):
    """SSE の文字列の列を [{"id", "event", "data", "comment"}] にする。"""
    out = []
    for m in messages:
        assert m.endswith("\n\n"), m
        item = {}
        for line in m[:-2].split("\n"):
            if line.startswith(":"):
                item["comment"] = line[1:].strip()
            else:
                key, _, value = line.partition(": ")
                item[key] = json.loads(value) if key == "data" else value
        out.append(item)
    return out


def logs(items):
    return [it for it in items if it.get("event") == "log"]


class FormatTests(unittest.TestCase):
    def test_format_message(self):
        self.assertEqual(format_message("reset", {"match_id": 1}), 'event: reset\ndata: {"match_id": 1}\n\n')
        self.assertEqual(format_message("log", {"text": "召喚"}, event_id="2:5"),
                         'id: 2:5\nevent: log\ndata: {"text": "召喚"}\n\n')

    def test_parse_last_event_id(self):
        self.assertEqual(parse_last_event_id("3:17"), (3, 17))
        for bad in (None, "", "x", "3", "a:b", "3:-1", "1:2:3"):
            self.assertIsNone(parse_last_event_id(bad), bad)

    def test_constants(self):
        self.assertEqual(STATE_MIN_INTERVAL, 0.05)
        self.assertEqual(HEARTBEAT_SECONDS, 15.0)


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.broker = SseBroker(clock=self.clock)
        self.book = LogBook()
        self.broker.attach(1, self.book)

    def test_connect_sends_reset_then_all_logs(self):
        add(self.book, 3)
        client = self.broker.connect()
        items = parse(client.poll())
        self.assertEqual(items[0], {"event": "reset", "data": {"match_id": 1}})
        self.assertEqual([it["id"] for it in logs(items)], ["1:1", "1:2", "1:3"])
        self.assertEqual(logs(items)[0]["data"], self.book.entries()[0].to_dict())
        self.assertEqual(client.poll(), [])

    def test_new_logs_in_order_without_gaps(self):
        client = self.broker.connect()
        client.poll()
        add(self.book, 2)
        first = logs(parse(client.poll()))
        add(self.book, 3, start_tick=2)
        second = logs(parse(client.poll()))
        self.assertEqual([it["data"]["seq"] for it in first + second], [1, 2, 3, 4, 5])

    def test_logs_appended_from_another_thread(self):
        client = self.broker.connect()
        client.poll()
        t = threading.Thread(target=add, args=(self.book, 200))
        t.start()
        got = []
        while t.is_alive() or len(got) < 200:
            got += [it["data"]["seq"] for it in logs(parse(client.poll()))]
            if len(got) < 200:
                client.wait(0.01)
        t.join()
        self.assertEqual(got, list(range(1, 201)))

    def test_reconnect_same_match_sends_only_after_seq(self):
        add(self.book, 5)
        client = self.broker.connect(last_event_id="1:3")
        items = parse(client.poll())
        self.assertNotIn("reset", [it.get("event") for it in items])
        self.assertEqual([it["id"] for it in logs(items)], ["1:4", "1:5"])

    def test_reconnect_up_to_date_sends_nothing(self):
        add(self.book, 2)
        client = self.broker.connect(last_event_id="1:2")
        self.assertEqual(client.poll(), [])

    def test_reconnect_other_match_sends_reset_and_all(self):
        add(self.book, 3)
        for last in ("0:2", "9:1", "garbage"):
            items = parse(self.broker.connect(last_event_id=last).poll())
            self.assertEqual(items[0], {"event": "reset", "data": {"match_id": 1}}, last)
            self.assertEqual([it["id"] for it in logs(items)], ["1:1", "1:2", "1:3"], last)

    def test_reconnect_seq_beyond_log_resets(self):
        add(self.book, 2)
        items = parse(self.broker.connect(last_event_id="1:9").poll())
        self.assertEqual(items[0]["event"], "reset")
        self.assertEqual(len(logs(items)), 2)

    def test_new_match_sends_reset_then_new_logs(self):
        client = self.broker.connect()
        add(self.book, 2)
        client.poll()
        book2 = LogBook()
        self.broker.attach(2, book2)
        add(self.book, 1)   # 古い試合の記録は配信しない
        add(book2, 2)
        items = parse(client.poll())
        self.assertEqual(items[0], {"event": "reset", "data": {"match_id": 2}})
        self.assertEqual([it["id"] for it in logs(items)], ["2:1", "2:2"])

    def test_no_match_yet(self):
        broker = SseBroker(clock=self.clock)
        client = broker.connect()
        self.assertEqual(client.poll(), [])
        book = LogBook()
        broker.attach(1, book)
        add(book, 1)
        items = parse(client.poll())
        self.assertEqual([it.get("event") for it in items], ["reset", "log"])

    def test_state_latest_only_with_min_interval(self):
        client = self.broker.connect()
        client.poll()
        self.broker.publish_state({"tick": 1})
        self.assertEqual(parse(client.poll()), [{"event": "state", "data": {"tick": 1}}])
        self.broker.publish_state({"tick": 2})
        self.broker.publish_state({"tick": 3})
        self.clock.t += 0.02
        self.assertEqual(client.poll(), [])
        self.assertAlmostEqual(client.next_due(), 0.03, places=6)
        self.clock.t += 0.03
        self.assertEqual(parse(client.poll()), [{"event": "state", "data": {"tick": 3}}])
        self.assertEqual(client.poll(), [])

    def test_state_sent_on_connect_and_after_logs(self):
        self.broker.publish_state({"tick": 0})
        add(self.book, 1)
        items = parse(self.broker.connect().poll())
        self.assertEqual([it.get("event") for it in items], ["reset", "log", "state"])

    def test_heartbeat(self):
        client = self.broker.connect()
        client.poll()
        self.clock.t += HEARTBEAT_SECONDS - 1
        self.assertEqual(client.poll(), [])
        self.clock.t += 1
        self.assertEqual(client.poll(), [": ping\n\n"])
        self.assertEqual(client.poll(), [])
        self.clock.t += HEARTBEAT_SECONDS
        self.assertEqual(client.poll(), [": ping\n\n"])

    def test_disconnect_closes_only_that_connection(self):
        broker = SseBroker()   # 実時計
        book = LogBook()
        broker.attach(1, book)
        good, bad = [], []

        def bad_write(data):
            raise BrokenPipeError("切断")

        c_good = broker.connect()
        c_bad = broker.connect()
        t_good = threading.Thread(target=c_good.serve, args=(good.append,))
        t_bad = threading.Thread(target=c_bad.serve, args=(bad_write,))
        t_good.start()
        t_bad.start()
        t_bad.join(2)
        self.assertFalse(t_bad.is_alive())
        self.assertTrue(c_bad.closed)
        self.assertNotIn(c_bad, broker.clients())
        add(book, 3)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and sum(b.count(b"event: log") for b in good) < 3:
            time.sleep(0.01)
        self.assertFalse(c_good.closed)
        self.assertIn(c_good, broker.clients())
        self.assertEqual(sum(b.count(b"event: log") for b in good), 3)
        self.assertTrue(all(isinstance(b, bytes) for b in good))
        c_good.close()
        t_good.join(2)
        self.assertFalse(t_good.is_alive())
        self.assertNotIn(c_good, broker.clients())
        self.assertEqual(book.subscriber_errors, [])

    def test_close_all(self):
        clients = [self.broker.connect() for _ in range(2)]
        self.broker.close()
        self.assertTrue(all(c.closed for c in clients))
        self.assertEqual(self.broker.clients(), [])


if __name__ == "__main__":
    unittest.main()
