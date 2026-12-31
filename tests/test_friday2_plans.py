import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_plans import detect_plan_a


class PlanATests(unittest.TestCase):
    @staticmethod
    def stamp(i):
        return (datetime(2026, 1, 1, tzinfo=timezone.utc)
                + timedelta(minutes=15*i)).isoformat()

    def test_buy_requires_sweep_then_strong_displacement(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 100.5, 98.5, 99.5),
            Candle(self.stamp(3), 99.5, 102, 99.4, 101.8),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "SELL_SIDE", "price": 99, "source": "EQL"}])
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "BUY")
        self.assertFalse(result["requires_retest"])

    def test_sweep_alone_does_not_qualify(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 100.5, 98.5, 99.5),
            Candle(self.stamp(3), 99.5, 100.2, 99.2, 99.8),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "SELL_SIDE", "price": 99}])
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("displacement", result["reason"].lower())

    def test_sell_requires_buy_side_sweep_then_bearish_displacement(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 102, 99.5, 100.5),
            Candle(self.stamp(3), 100.5, 100.6, 98, 98.2),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "BUY_SIDE", "price": 101}])
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "SELL")

    def test_weak_body_rejected_even_when_sweep_exists(self):
        candles = [
            Candle(self.stamp(0), 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 100.5, 98.5, 99.5),
            Candle(self.stamp(3), 99.5, 102, 99.4, 100.0),
        ]
        result = detect_plan_a(candles, 1.0, [{"kind": "SELL_SIDE", "price": 99}])
        self.assertEqual(result["status"], "WAIT")

    def test_rejects_naive_duplicate_or_bad_ohlc(self):
        bad = [
            Candle("2026-01-01T00:00:00", 100, 101, 99, 100),
            Candle(self.stamp(1), 100, 101, 99, 100),
            Candle(self.stamp(2), 100, 101, 99, 100),
            Candle(self.stamp(3), 100, 101, 99, 100),
        ]
        self.assertEqual(detect_plan_a(bad, 1)["status"], "WAIT")
        duplicate = [Candle(self.stamp(0),100,101,99,100),
                     Candle(self.stamp(1),100,101,99,100),
                     Candle(self.stamp(1),100,101,99,100),
                     Candle(self.stamp(3),100,101,99,100)]
        self.assertEqual(detect_plan_a(duplicate, 1)["status"], "WAIT")


if __name__ == "__main__":
    unittest.main()
