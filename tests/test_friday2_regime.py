"""F.R.I.D.A.Y. 2.0 regime intelligence tests."""
import unittest
import math
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_regime import classify_market_regime, classify_multi_timeframe_regime


def make_bars(n=80, step=0.2, amplitude=0.25):
    rows = []
    price = 2000.0
    for i in range(n):
        prior = price
        price += step
        stamp = (datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i)).isoformat()
        rows.append(Candle(stamp, prior, max(prior, price) + amplitude,
                           min(prior, price) - amplitude, price))
    return rows


def ranging_bars(n=80):
    rows = []
    for i in range(n):
        price = 2000.0 + 0.5 * math.sin(i * 2.0 * math.pi / 12.0)
        stamp = (datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i)).isoformat()
        rows.append(Candle(stamp, price, price + 0.1, price - 0.1, price))
    return rows

class Friday2RegimeTests(unittest.TestCase):
    def test_bullish_trend(self):
        result = classify_market_regime(make_bars(), "M15")
        self.assertEqual((result.status, result.regime, result.direction),
                         ("READY", "TRENDING_UP", "BULLISH"))

    def test_bearish_trend(self):
        result = classify_market_regime(make_bars(step=-0.2), "M15")
        self.assertEqual((result.regime, result.direction), ("TRENDING_DOWN", "BEARISH"))

    def test_range(self):
        result = classify_market_regime(ranging_bars(), "M5")
        self.assertEqual(result.regime, "RANGING")
        self.assertEqual(result.direction, "NEUTRAL")

    def test_compression(self):
        rows = make_bars(70, step=0.0, amplitude=2.0)
        for i in range(60, 70):
            price = 2000.0 + (0.01 if i % 2 else -0.01)
            old = rows[i]
            rows[i] = Candle(old.time, price, price + 0.02, price - 0.02, price)
        result = classify_market_regime(rows, "M5")
        self.assertTrue(result.compression)
        self.assertEqual(result.regime, "COMPRESSION")

    def test_prior_range_break_is_transition(self):
        rows = ranging_bars()
        last = rows[-1]
        rows[-1] = Candle(last.time, 2001.0, 2003.0, 2000.9, 2002.5)
        result = classify_market_regime(rows, "M5")
        self.assertTrue(result.transition)
        self.assertEqual(result.regime, "TRANSITION")

    def test_volatility_is_reported(self):
        result = classify_market_regime(make_bars(), "M5")
        self.assertIn(result.volatility, {"LOW", "NORMAL", "HIGH"})
        self.assertGreater(result.atr, 0)

    def test_insufficient_history_unavailable(self):
        self.assertEqual(classify_market_regime(make_bars(59), "M5").status, "UNAVAILABLE")

    def test_naive_timestamp_unavailable(self):
        rows = make_bars()
        last = rows[-1]
        rows[-1] = Candle("2027-01-01T01:19:00", last.open, last.high, last.low, last.close)
        self.assertEqual(classify_market_regime(rows, "M5").status, "UNAVAILABLE")

    def test_duplicate_timestamp_unavailable(self):
        rows = make_bars()
        last, previous = rows[-1], rows[-2]
        rows[-1] = Candle(previous.time, last.open, last.high, last.low, last.close)
        self.assertEqual(classify_market_regime(rows, "M5").status, "UNAVAILABLE")

    def test_invalid_ohlc_unavailable(self):
        rows = make_bars()
        last = rows[-1]
        rows[-1] = Candle(last.time, last.open, last.low - 1, last.low, last.close)
        self.assertEqual(classify_market_regime(rows, "M5").status, "UNAVAILABLE")

    def test_overflowing_finite_values_unavailable(self):
        rows = make_bars()
        rows = [Candle(c.time, 1.0, 1e308, 0.1, 1.0) for c in rows]
        self.assertEqual(classify_market_regime(rows, "M5").status, "UNAVAILABLE")

    def test_future_append_does_not_mutate_prior_snapshot(self):
        rows = make_bars()
        before = classify_market_regime(rows, "M5")
        later = rows + [Candle(
            (datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=80)).isoformat(),
            2016.0, 2017.0, 2015.5, 2016.5)]
        self.assertEqual(before, classify_market_regime(rows[:], "M5"))
        self.assertNotEqual(before.close, classify_market_regime(later, "M5").close)

    def test_multitimeframe_conflict_explicit(self):
        result = classify_multi_timeframe_regime({
            "M15": make_bars(step=0.2), "H1": make_bars(step=-0.2)})
        self.assertEqual(result.alignment, "CONFLICT")
        self.assertEqual(result.regime, "MIXED")

    def test_multitimeframe_requires_all_archives(self):
        result = classify_multi_timeframe_regime({"M15": make_bars(), "H1": make_bars(10)})
        self.assertEqual(result.status, "UNAVAILABLE")

    def test_empty_multitimeframe_unavailable(self):
        self.assertEqual(classify_multi_timeframe_regime({}).status, "UNAVAILABLE")


    def test_low_volatility_is_classified(self):
        rows = make_bars()
        for i in range(52, 66):
            old = rows[i]
            rows[i] = Candle(old.time, old.open,
                             max(old.open, old.close) + 2.0,
                             min(old.open, old.close) - 2.0, old.close)
        result = classify_market_regime(rows, "M5")
        self.assertEqual(result.status, "READY")
        self.assertEqual(result.volatility, "LOW")
        self.assertLessEqual(result.atr_ratio, 0.7)

    def test_high_volatility_is_classified(self):
        rows = make_bars()
        for i in range(66, 80):
            old = rows[i]
            rows[i] = Candle(old.time, old.open,
                             max(old.open, old.close) + 2.0,
                             min(old.open, old.close) - 2.0, old.close)
        result = classify_market_regime(rows, "M5")
        self.assertEqual(result.status, "READY")
        self.assertEqual(result.volatility, "HIGH")
        self.assertGreaterEqual(result.atr_ratio, 1.5)

    def test_flat_zero_atr_is_unavailable(self):
        rows = []
        for i in range(80):
            stamp = (datetime(2027, 1, 1, tzinfo=timezone.utc)
                     + timedelta(minutes=i)).isoformat()
            rows.append(Candle(stamp, 2000.0, 2000.0, 2000.0, 2000.0))
        result = classify_market_regime(rows, "M5")
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertIsNone(result.atr)

    def test_blank_timeframe_is_unavailable(self):
        self.assertEqual(classify_market_regime(make_bars(), "   ").status,
                         "UNAVAILABLE")

    def test_mixed_type_timeframe_keys_fail_closed(self):
        result = classify_multi_timeframe_regime({
            "M5": make_bars(), 15: make_bars()
        })
        self.assertEqual(result.status, "UNAVAILABLE")
        self.assertEqual(result.regime, "UNRESOLVED")


if __name__ == "__main__":
    unittest.main()
