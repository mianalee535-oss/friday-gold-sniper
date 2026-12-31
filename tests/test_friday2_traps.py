import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from friday2_core import Candle, swing_points
import friday2_traps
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


    def test_swing_points_computed_once_for_trap_scan(self):
        rows = make_rows()
        original = friday2_traps.swing_points
        with patch.object(friday2_traps, "swing_points", wraps=original) as swings:
            result = detect_trap(rows, 1.0)
        self.assertEqual(result["status"], "CLEAR")
        swings.assert_called_once_with(rows)


    def test_cached_swings_match_every_causal_prefix_and_lookback(self):
        rows = make_rows(48)
        full_highs, full_lows = swing_points(rows)
        for start in range(0, 12):
            for stop in range(start + 12, len(rows) + 1):
                expected_highs, expected_lows = swing_points(rows[start:stop])
                cached_highs = [
                    (index - start, price)
                    for index, price in full_highs
                    if start + 2 <= index < stop - 2
                ]
                cached_lows = [
                    (index - start, price)
                    for index, price in full_lows
                    if start + 2 <= index < stop - 2
                ]
                self.assertEqual(cached_highs, expected_highs)
                self.assertEqual(cached_lows, expected_lows)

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
