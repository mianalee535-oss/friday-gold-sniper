"""Market-regime classifier causal, numeric and fail-closed tests."""
import unittest
from datetime import datetime, timedelta, timezone
from aura_regime import classify_regime, classify_multi_timeframe


def make_bars(n=80, step=0.2, amplitude=0.25):
    rows = []
    price = 100.0
    for i in range(n):
        prior = price
        price += step
        rows.append({
            "open": prior,
            "high": max(prior, price) + amplitude,
            "low": min(prior, price) - amplitude,
            "close": price,
            "close_time": (datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i)).isoformat(),
        })
    return rows


class RegimeTests(unittest.TestCase):
    def test_sustained_rise_detects_bullish_direction(self):
        result = classify_regime(make_bars(), "M15")
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.direction, "BULLISH")
        self.assertEqual(result.regime, "TRENDING_UP")

    def test_sustained_fall_detects_bearish_direction(self):
        result = classify_regime(make_bars(step=-0.2), "M15")
        self.assertEqual(result.direction, "BEARISH")
        self.assertEqual(result.regime, "TRENDING_DOWN")

    def test_insufficient_history_unavailable(self):
        self.assertEqual(classify_regime(make_bars(59), "M5").state, "UNAVAILABLE")

    def test_naive_timestamp_unavailable(self):
        rows = make_bars()
        rows[-1]["close_time"] = "2027-01-01T01:19:00"
        self.assertEqual(classify_regime(rows, "M5").state, "UNAVAILABLE")

    def test_duplicate_timestamp_unavailable(self):
        rows = make_bars()
        rows[-1]["close_time"] = rows[-2]["close_time"]
        self.assertEqual(classify_regime(rows, "M5").state, "UNAVAILABLE")

    def test_invalid_ohlc_unavailable(self):
        rows = make_bars()
        rows[-1]["high"] = rows[-1]["low"] - 1
        self.assertEqual(classify_regime(rows, "M5").state, "UNAVAILABLE")

    def test_huge_finite_inputs_that_overflow_unavailable(self):
        rows = make_bars()
        for row in rows:
            row.update({"open": 0.0, "high": 1e308, "low": -1e308, "close": 0.0})
        self.assertEqual(classify_regime(rows, "M5").state, "UNAVAILABLE")

    def test_future_append_does_not_mutate_prior_snapshot(self):
        rows = make_bars()
        before = classify_regime(rows, "M5")
        later = rows + [{
            "open": 116.0, "high": 117.0, "low": 115.5, "close": 116.5,
            "close_time": (datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=80)).isoformat(),
        }]
        self.assertEqual(before, classify_regime(rows[:], "M5"))
        self.assertNotEqual(before.close, classify_regime(later, "M5").close)

    def test_multitimeframe_conflict_is_explicit(self):
        result = classify_multi_timeframe({
            "M15": make_bars(step=0.2),
            "H1": make_bars(step=-0.2),
        })
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.alignment, "CONFLICT")
        self.assertEqual(result.regime, "MIXED")

    def test_multitimeframe_requires_every_archive_valid(self):
        result = classify_multi_timeframe({"M15": make_bars(), "H1": make_bars(20)})
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_empty_multitimeframe_input_unavailable(self):
        self.assertEqual(classify_multi_timeframe({}).state, "UNAVAILABLE")

    def test_zero_range_and_zero_atr_unavailable(self):
        rows = [{
            "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
            "close_time": (datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i)).isoformat(),
        } for i in range(80)]
        self.assertEqual(classify_regime(rows, "M15").state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
