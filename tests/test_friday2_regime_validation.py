import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_regime_validation import validate_market_regime


def bars(n=100, step=0.2):
    result = []
    price = 2000.0
    for i in range(n):
        previous = price
        price += step
        stamp = (datetime(2027, 1, 1, tzinfo=timezone.utc)
                 + timedelta(minutes=5 * i)).isoformat()
        result.append(Candle(stamp, previous, max(previous, price) + 0.1,
                             min(previous, price) - 0.1, price))
    return result


class RegimeValidationTests(unittest.TestCase):
    def test_walk_forward_returns_causal_samples(self):
        result = validate_market_regime(bars(), "M5", horizon=10, warmup=60)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["sample_count"], 31)
        self.assertEqual(result["samples"][0]["decision_time"], bars()[59].time)
        self.assertEqual(result["samples"][0]["label_start_time"], bars()[60].time)
        self.assertFalse(result["probabilities_available"])
        self.assertFalse(result["trade_metrics_available"])

    def test_future_mutation_cannot_change_first_prediction(self):
        original = bars()
        changed = list(original)
        for i in range(60, len(changed)):
            c = changed[i]
            changed[i] = Candle(c.time, c.open, c.high + 30, c.low - 30, c.close - 10)
        a = validate_market_regime(original, "M5", horizon=10, warmup=60)
        b = validate_market_regime(changed, "M5", horizon=10, warmup=60)
        self.assertEqual(a["samples"][0]["predicted_regime"],
                         b["samples"][0]["predicted_regime"])
        self.assertEqual(a["samples"][0]["predicted_direction"],
                         b["samples"][0]["predicted_direction"])

    def test_gap_fails_closed_when_limit_configured(self):
        rows = bars()
        c = rows[70]
        rows[70] = Candle(
            (datetime.fromisoformat(c.time) + timedelta(hours=2)).isoformat(),
            c.open, c.high, c.low, c.close)
        result = validate_market_regime(rows, "M5", max_gap_seconds=600)
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertIn("gap", result["reason"].lower())

    def test_insufficient_history_is_not_scored(self):
        result = validate_market_regime(bars(65), "M5", horizon=10, warmup=60)
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(result["samples"], [])

    def test_bad_ohlc_fails_closed(self):
        rows = bars()
        c = rows[80]
        rows[80] = Candle(c.time, c.open, c.low - 1, c.low, c.close)
        result = validate_market_regime(rows, "M5")
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_duplicate_time_fails_closed(self):
        rows = bars()
        c, prev = rows[-1], rows[-2]
        rows[-1] = Candle(prev.time, c.open, c.high, c.low, c.close)
        self.assertEqual(validate_market_regime(rows, "M5")["status"], "UNAVAILABLE")

    def test_invalid_parameters_rejected(self):
        with self.assertRaises(ValueError):
            validate_market_regime(bars(), "M5", horizon=0)
        with self.assertRaises(ValueError):
            validate_market_regime(bars(), "M5", warmup=59)
        with self.assertRaises(ValueError):
            validate_market_regime(bars(), "M5", step=0)

    def test_overflowed_future_label_is_skipped_safely(self):
        rows = bars()
        for i in range(90, 100):
            old = rows[i]
            rows[i] = Candle(old.time, old.open, 1e308, 1e307, old.close)
        result = validate_market_regime(rows, "M5", horizon=10, warmup=60)
        self.assertEqual(result["status"], "READY")
        self.assertLess(result["sample_count"], 31)


if __name__ == "__main__":
    unittest.main()
