import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_traps import detect_trap


def make_rows(count=30):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(count):
        p = 2000 + (i % 5) * 0.1
        rows.append(Candle((start + timedelta(minutes=5*i)).isoformat(),
                           p, p + 0.5, p - 0.5, p + 0.1))
    return rows


class TrapTests(unittest.TestCase):
    def test_normal_market_clear(self):
        self.assertEqual(detect_trap(make_rows(), 1.0)["status"], "CLEAR")

    def test_invalid_history_fails_closed(self):
        self.assertEqual(detect_trap(make_rows()[:5], 1.0)["status"], "UNAVAILABLE")

    def test_invalid_atr_fails_closed(self):
        self.assertEqual(detect_trap(make_rows(), 0)["status"], "UNAVAILABLE")

    def test_bad_threshold_fails_closed(self):
        self.assertEqual(detect_trap(make_rows(), 1.0, retest_window=21)["status"], "UNAVAILABLE")

    def test_naive_timestamp_fails_closed(self):
        rows = make_rows()
        rows[-1] = Candle("2026-01-01T04:00:00", 2000, 2001, 1999, 2000)
        self.assertEqual(detect_trap(rows, 1.0)["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
