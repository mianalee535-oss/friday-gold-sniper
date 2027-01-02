"""Causal and fail-closed tests for AURA multi-timeframe context."""
import unittest
from aura_context import analyse_timeframe, build_multi_timeframe_context


def bars(n=40, trend=1.0):
    result = []
    price = 100.0
    for i in range(n):
        price += trend * 0.2
        result.append({"open": price - 0.05, "high": price + 0.3,
                       "low": price - 0.3, "close": price,
                       "close_time": f"2027-01-01T00:{i:02d}:00+00:00"})
    return result


class AURAContextTests(unittest.TestCase):
    def test_valid_history_returns_context(self):
        result = analyse_timeframe(bars(), "M15")
        self.assertIsNotNone(result)
        self.assertEqual(result.bars_used, 40)

    def test_insufficient_history_fails_closed(self):
        self.assertIsNone(analyse_timeframe(bars(29), "M15"))

    def test_non_chronological_history_fails_closed(self):
        data = bars()
        data[20], data[21] = data[21], data[20]
        self.assertIsNone(analyse_timeframe(data, "M15"))

    def test_extremely_large_integer_price_fails_closed_without_crashing(self):
        data = bars()
        data[-1]["close"] = 10 ** 1000
        self.assertIsNone(analyse_timeframe(data, "M15"))

    def test_finite_prices_that_overflow_derived_metrics_fail_closed(self):
        data = bars()
        for bar in data:
            bar.update({"open": 0.0, "high": 1e308,
                        "low": -1e308, "close": 0.0})
        self.assertIsNone(analyse_timeframe(data, "M15"))

    def test_invalid_ohlc_fails_closed(self):
        data = bars()
        data[-1]["high"] = data[-1]["low"] - 1
        self.assertIsNone(analyse_timeframe(data, "M15"))

    def test_timezone_offsets_are_compared_as_instants(self):
        data = bars()
        data[-2]["close_time"] = "2027-01-01T01:38:00+01:00"
        data[-1]["close_time"] = "2027-01-01T00:39:00+00:00"
        self.assertIsNotNone(analyse_timeframe(data, "M15"))

    def test_timezone_offsets_that_reverse_order_are_rejected(self):
        data = bars()
        data[-2]["close_time"] = "2027-01-01T01:39:00+01:00"
        data[-1]["close_time"] = "2027-01-01T00:38:00+00:00"
        self.assertIsNone(analyse_timeframe(data, "M15"))

    def test_future_append_does_not_change_prior_snapshot(self):
        data = bars()
        before = analyse_timeframe(data, "M15")
        future = {"open": 108.0, "high": 111.0, "low": 107.5, "close": 110.0,
                  "close_time": "2027-01-01T00:40:00+00:00"}
        extended = data + [future]
        after = analyse_timeframe(extended, "M15")
        self.assertEqual(before, analyse_timeframe(data[:], "M15"))
        self.assertNotEqual(before.close, after.close)

    def test_mtf_context_requires_every_supplied_archive_valid(self):
        result = build_multi_timeframe_context({"M15": bars(), "H1": bars(10)})
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_aligned_timeframes_report_bullish_context(self):
        result = build_multi_timeframe_context({"M15": bars(), "H1": bars()})
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.alignment, "BULLISH")

    def test_conflicting_timeframes_are_not_forced_into_one_bias(self):
        result = build_multi_timeframe_context({"M15": bars(40, 1), "H1": bars(40, -1)})
        self.assertEqual(result.alignment, "CONFLICT")

    def test_empty_archives_unavailable(self):
        self.assertEqual(build_multi_timeframe_context({}).state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
