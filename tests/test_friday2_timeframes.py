import unittest

from friday2_core import Candle
from friday2_timeframes import build_h4_context


class H4ContextTests(unittest.TestCase):
    @staticmethod
    def trend(count, direction):
        rows = []
        for i in range(count):
            close = 2000 + direction * i * 0.5
            rows.append(Candle(f"h4-{i}", close - direction * 0.1,
                               close + 0.4, close - 0.4, close))
        return rows

    def test_h4_bullish_context_from_closed_candles(self):
        result = build_h4_context(self.trend(30, 1))
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["bias"], "BULLISH")
        self.assertIn("last_closed_candle", result)
        self.assertIn("swing_highs", result)

    def test_h4_bearish_context_from_closed_candles(self):
        result = build_h4_context(self.trend(30, -1))
        self.assertEqual(result["bias"], "BEARISH")

    def test_h4_insufficient_history_fails_closed(self):
        result = build_h4_context(self.trend(20, 1))
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["bias"], "UNKNOWN")

    def test_h4_rejects_unvalidated_candle_objects(self):
        result = build_h4_context([{"close": 2000}])
        self.assertEqual(result["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
