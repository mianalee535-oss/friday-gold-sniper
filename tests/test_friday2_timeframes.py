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


class H4CoordinationTests(unittest.TestCase):
    def test_bullish_h4_aligns_with_buy_candidate(self):
        from friday2_timeframes import coordinate_h4_with_setup
        result = coordinate_h4_with_setup(
            {"status": "CANDIDATE", "direction": "BUY"},
            {"status": "READY", "bias": "BULLISH"},
        )
        self.assertEqual(result["status"], "ALIGNED")
        self.assertFalse(result["trade_filter_applied"])

    def test_bearish_h4_flags_buy_as_counter_trend_without_blocking(self):
        from friday2_timeframes import coordinate_h4_with_setup
        result = coordinate_h4_with_setup(
            {"status": "CANDIDATE", "direction": "BUY"},
            {"status": "READY", "bias": "BEARISH"},
        )
        self.assertEqual(result["status"], "COUNTER_TREND")
        self.assertFalse(result["trade_filter_applied"])

    def test_neutral_h4_is_reported_separately(self):
        from friday2_timeframes import coordinate_h4_with_setup
        result = coordinate_h4_with_setup(
            {"status": "CANDIDATE", "direction": "SELL"},
            {"status": "READY", "bias": "NEUTRAL"},
        )
        self.assertEqual(result["status"], "NEUTRAL")

    def test_missing_h4_does_not_claim_alignment(self):
        from friday2_timeframes import coordinate_h4_with_setup
        result = coordinate_h4_with_setup(
            {"status": "CANDIDATE", "direction": "BUY"},
            {"status": "UNAVAILABLE", "bias": "UNKNOWN"},
        )
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_no_candidate_is_not_misclassified(self):
        from friday2_timeframes import coordinate_h4_with_setup
        result = coordinate_h4_with_setup(
            {"status": "WAIT", "reason": "No trigger"},
            {"status": "READY", "bias": "BULLISH"},
        )
        self.assertEqual(result["status"], "NO_SETUP")


if __name__ == "__main__":
    unittest.main()
