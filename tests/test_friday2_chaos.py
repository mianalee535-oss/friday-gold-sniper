import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_chaos import assess_market_chaos


class ChaosShieldTests(unittest.TestCase):
    def make_rows(self, final_ranges=None):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = []
        for i in range(23):
            center = 2000.0 + i * 0.1
            width = 0.2
            if final_ranges and i >= 23 - len(final_ranges):
                width = final_ranges[i - (23 - len(final_ranges))]
            rows.append(Candle(
                (start + timedelta(minutes=5 * i)).isoformat(),
                center, center + width / 2, center - width / 2, center
            ))
        return rows

    def test_normal_volatility_is_clear(self):
        result = assess_market_chaos(self.make_rows())
        self.assertEqual(result["status"], "CLEAR", result)

    def test_single_abnormal_candle_triggers_chaos(self):
        result = assess_market_chaos(self.make_rows([1.0]))
        self.assertEqual(result["status"], "CHAOS", result)
        self.assertIn("single-candle range", result["reason"])

    def test_sustained_volatility_expansion_triggers_chaos(self):
        result = assess_market_chaos(self.make_rows([0.8, 0.8, 0.8]))
        self.assertEqual(result["status"], "CHAOS", result)
        self.assertIn("recent median range", result["reason"])

    def test_large_open_gap_triggers_chaos(self):
        rows = self.make_rows()
        last = rows[-1]
        rows[-1] = Candle(last.time, last.open + 0.5, last.high + 0.5,
                          last.low + 0.5, last.close + 0.5)
        result = assess_market_chaos(rows)
        self.assertEqual(result["status"], "CHAOS", result)
        self.assertIn("open gap", result["reason"])

    def test_insufficient_history_is_unavailable_not_clear(self):
        result = assess_market_chaos(self.make_rows()[:22])
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_duplicate_or_unordered_timestamps_fail_closed(self):
        rows = self.make_rows()
        rows[-1] = rows[-2]
        self.assertEqual(assess_market_chaos(rows)["status"], "UNAVAILABLE")

    def test_naive_timestamp_fails_closed(self):
        rows = self.make_rows()
        last = rows[-1]
        rows[-1] = Candle(last.time.replace("+00:00", ""), last.open,
                          last.high, last.low, last.close)
        self.assertEqual(assess_market_chaos(rows)["status"], "UNAVAILABLE")

    def test_invalid_threshold_fails_closed(self):
        self.assertEqual(
            assess_market_chaos(self.make_rows(), spike_multiple=float("nan"))["status"],
            "UNAVAILABLE",
        )


if __name__ == "__main__":
    unittest.main()
