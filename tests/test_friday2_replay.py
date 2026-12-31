"""Tests for as-of closed-candle slicing and coverage diagnostics."""
import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_replay import audit_candle_coverage, closed_candles_as_of


def candles(start, count, minutes):
    return [
        Candle((start + timedelta(minutes=i * minutes)).isoformat(),
               2000.0, 2002.0, 1998.0, 2001.0)
        for i in range(count)
    ]


class AsOfReplayTests(unittest.TestCase):
    def test_exact_close_boundary_is_admitted(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 3, 15)
        decision = start + timedelta(minutes=30)
        self.assertEqual(closed_candles_as_of(data, "M15", decision), data[:2])

    def test_one_second_before_close_excludes_candle(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 3, 15)
        decision = start + timedelta(minutes=29, seconds=59)
        self.assertEqual(closed_candles_as_of(data, "M15", decision), data[:1])

    def test_higher_timeframe_candle_not_admitted_before_close(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 2, 60)
        decision = start + timedelta(minutes=60)
        self.assertEqual(closed_candles_as_of(data, "H1", decision), data[:1])

    def test_future_data_mutation_does_not_change_as_of_history(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 5, 5)
        decision = start + timedelta(minutes=15)
        before = closed_candles_as_of(data, "M5", decision)
        data[-1] = Candle(data[-1].time, 2100, 2200, 2000, 2150)
        after = closed_candles_as_of(data, "M5", decision)
        self.assertEqual(before, after)

    def test_rejects_naive_decision_time(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            closed_candles_as_of(candles(start, 2, 5), "M5",
                                 datetime(2026, 1, 1, 0, 10))

    def test_rejects_unordered_or_duplicate_candles(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 3, 5)
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            closed_candles_as_of([data[1], data[0]], "M5",
                                 start + timedelta(hours=1))
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            audit_candle_coverage({"M5": [data[0], data[0]]})

    def test_coverage_reports_gap_without_calling_it_a_market_closure(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 2, 5) + candles(start + timedelta(minutes=20), 1, 5)
        report = audit_candle_coverage({"M5": data})["M5"]
        self.assertEqual(report["gap_count"], 1)
        self.assertEqual(report["gaps"][0]["missing_interval_slots"], 2)
        self.assertIn("NOT_ASSESSED", report["session_interpretation"])

    def test_coverage_marks_irregular_gap(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 2, 5)
        data.append(Candle((start + timedelta(minutes=13)).isoformat(),
                           2000, 2002, 1998, 2001))
        report = audit_candle_coverage({"M5": data})["M5"]
        self.assertEqual(report["irregular_gap_count"], 1)
        self.assertIsNone(report["gaps"][0]["missing_interval_slots"])


if __name__ == "__main__":
    unittest.main()
