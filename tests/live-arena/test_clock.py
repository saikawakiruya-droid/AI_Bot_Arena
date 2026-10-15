import threading
import time
import unittest

import helpers  # noqa: F401  (sys.path の設定)
import live_arena  # noqa: F401
from live_arena.clock import FakeClock, RealClock


class FakeClockTests(unittest.TestCase):
    def test_starts_and_advances(self):
        c = FakeClock()
        self.assertEqual(c.now(), 0.0)
        c.advance(1.5)
        self.assertEqual(c.now(), 1.5)
        self.assertEqual(FakeClock(start=10.0).now(), 10.0)

    def test_wait_with_timeout_advances_and_returns_immediately(self):
        c = FakeClock()
        wake = threading.Event()
        t0 = time.monotonic()
        self.assertFalse(c.wait(wake, 2.0))
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertEqual(c.now(), 2.0)
        self.assertFalse(c.wait(wake, 0.2))
        self.assertAlmostEqual(c.now(), 2.2)

    def test_wait_when_woken_does_not_advance(self):
        c = FakeClock()
        wake = threading.Event()
        wake.set()
        self.assertTrue(c.wait(wake, 5.0))
        self.assertEqual(c.now(), 0.0)
        self.assertTrue(wake.is_set())  # クリアしない

    def test_wait_without_timeout_blocks_until_woken(self):
        c = FakeClock()
        wake = threading.Event()
        out = []
        t = threading.Thread(target=lambda: out.append(c.wait(wake, None)))
        t.start()
        t.join(0.1)
        self.assertTrue(t.is_alive())
        self.assertEqual(out, [])
        wake.set()
        t.join(2)
        self.assertFalse(t.is_alive())
        self.assertEqual(out, [True])
        self.assertEqual(c.now(), 0.0)

    def test_negative_advance_rejected(self):
        with self.assertRaises(ValueError):
            FakeClock().advance(-1)


class RealClockTests(unittest.TestCase):
    def test_now_is_monotonic(self):
        c = RealClock()
        a = c.now()
        b = c.now()
        self.assertGreaterEqual(b, a)

    def test_wait_timeout_and_wake(self):
        c = RealClock()
        wake = threading.Event()
        t0 = c.now()
        self.assertFalse(c.wait(wake, 0.05))
        self.assertGreaterEqual(c.now() - t0, 0.04)
        wake.set()
        self.assertTrue(c.wait(wake, 5))
        self.assertTrue(wake.is_set())


if __name__ == "__main__":
    unittest.main()
