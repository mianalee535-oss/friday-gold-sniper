"""Tests for AURA's causal momentum/volatility expansion observer."""
import unittest
from aura_momentum import detect_momentum_expansion


def make_bars(n=31):
    bars = []
    for i in range(n):
        bars.append({
            "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
            "close_time": f"2027-01-01T00:{i:02d}:00+00:00",
        })
    return bars


class AURAMomentumTests(unittest.TestCase):
    def test_detects_bullish_displacement_and_expansion(self):
        bars = make_bars()
        bars[-1].update(open=100.0, high=104.0, low=99.8, close=103.8)
        result = detect_momentum_expansion(bars)
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.event.direction, "BULLISH")
        self.assertGreaterEqual(result.event.expansion_ratio, 1.5)

    def test_detects_bearish_displacement_and_expansion(self):
        bars = make_bars()
        bars[-1].update(open=100.0, high=100.2, low=96.0, close=96.2)
        result = detect_momentum_expansion(bars)
        self.assertEqual(result.event.direction, "BEARISH")

    def test_small_move_is_not_a_candidate(self):
        bars = make_bars()
        bars[-1].update(open=100.0, high=101.0, low=99.0, close=100.2)
        self.assertIsNone(detect_momentum_expansion(bars).event)

    def test_small_range_is_not_expansion(self):
        bars = make_bars()
        bars[-1].update(open=100.0, high=100.7, low=99.3, close=100.6)
        self.assertIsNone(detect_momentum_expansion(bars).event)

    def test_short_history_fails_closed(self):
        self.assertEqual(detect_momentum_expansion(make_bars(10)).state, "UNAVAILABLE")

    def test_finite_prices_that_overflow_derived_metrics_fail_closed(self):
        bars = make_bars()
        for bar in bars:
            bar.update(open=0.0, high=1e308, low=-1e308, close=0.0)
        self.assertEqual(detect_momentum_expansion(bars).state, "UNAVAILABLE")

    def test_bad_ohlc_fails_closed(self):
        bars = make_bars()
        bars[-1]["low"] = 105.0
        self.assertEqual(detect_momentum_expansion(bars).state, "UNAVAILABLE")

    def test_duplicate_timestamp_fails_closed(self):
        bars = make_bars()
        bars[-1]["close_time"] = bars[-2]["close_time"]
        self.assertEqual(detect_momentum_expansion(bars).state, "UNAVAILABLE")

    def test_invalid_threshold_fails_closed(self):
        self.assertEqual(detect_momentum_expansion(make_bars(), min_body_fraction=0).state,
                         "UNAVAILABLE")

    def test_extremely_large_integer_bar_price_fails_closed(self):
        bars = make_bars()
        bars[-1]["close"] = 10 ** 1000
        self.assertEqual(detect_momentum_expansion(bars).state, "UNAVAILABLE")

    def test_timezone_offsets_are_compared_as_instants(self):
        bars = make_bars()
        bars[-2]["close_time"] = "2027-01-01T01:24:00+01:00"
        bars[-1]["close_time"] = "2027-01-01T00:23:00+00:00"
        self.assertEqual(detect_momentum_expansion(bars).state, "UNAVAILABLE")

    def test_future_bars_are_not_required_for_current_observation(self):
        bars = make_bars()
        bars[-1].update(open=100.0, high=104.0, low=99.8, close=103.8)
        result = detect_momentum_expansion(bars)
        extended = bars + [dict(make_bars(32)[-1], high=999.0, low=1.0, close=500.0)]
        # Replaying the same historical prefix is invariant to later observations.
        self.assertEqual(result, detect_momentum_expansion(extended[:len(bars)]))
        self.assertEqual(result.event.direction, "BULLISH")


if __name__ == "__main__":
    unittest.main()
