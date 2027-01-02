"""Tests for causal, research-only Wyckoff-style OHLC observations."""
import unittest

from aura_wyckoff import detect_wyckoff_events


def make_bars(n=12):
    return [
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
         "close_time": f"2027-01-01T00:{i:02d}:00+00:00"}
        for i in range(n)
    ]


class AURAWyckoffTests(unittest.TestCase):
    def test_spring_hypothesis(self):
        bars = make_bars()
        bars[-1].update(low=98.0, close=99.5)
        self.assertEqual(detect_wyckoff_events(bars, 10).events[-1].event,
                         "SPRING_HYPOTHESIS")

    def test_upthrust_hypothesis(self):
        bars = make_bars()
        bars[-1].update(high=102.0, close=100.5)
        self.assertEqual(detect_wyckoff_events(bars, 10).events[-1].event,
                         "UPTHRUST_HYPOTHESIS")

    def test_sign_of_strength_hypothesis(self):
        bars = make_bars()
        bars[-1].update(high=103.0, close=102.0)
        self.assertEqual(detect_wyckoff_events(bars, 10).events[-1].event,
                         "SIGN_OF_STRENGTH_HYPOTHESIS")

    def test_sign_of_weakness_hypothesis(self):
        bars = make_bars()
        bars[-1].update(low=97.0, close=98.0)
        self.assertEqual(detect_wyckoff_events(bars, 10).events[-1].event,
                         "SIGN_OF_WEAKNESS_HYPOTHESIS")

    def test_prior_range_excludes_current_bar(self):
        bars = make_bars()
        bars[-1].update(high=110.0, close=105.0)
        event = detect_wyckoff_events(bars, 10).events[-1]
        self.assertEqual(event.reference_level, 101.0)

    def test_future_append_preserves_prior_events(self):
        bars = make_bars()
        bars[-1].update(low=98.0, close=99.5)
        before = detect_wyckoff_events(bars, 10)
        extended = bars + [dict(make_bars(13)[-1], close_time="2027-01-01T00:12:00+00:00")]
        after = detect_wyckoff_events(extended, 10)
        self.assertEqual(before.events, after.events[:len(before.events)])

    def test_extremely_large_integer_price_fails_closed(self):
        bars = make_bars()
        bars[-1]["close"] = 10 ** 1000
        self.assertEqual(detect_wyckoff_events(bars, 10).state, "UNAVAILABLE")

    def test_timezone_offsets_are_compared_as_instants(self):
        bars = make_bars()
        bars[-2]["close_time"] = "2027-01-01T01:24:00+01:00"
        bars[-1]["close_time"] = "2027-01-01T00:23:00+00:00"
        self.assertEqual(detect_wyckoff_events(bars, 10).state, "UNAVAILABLE")

    def test_invalid_ohlc_fails_closed(self):
        bars = make_bars()
        bars[-1]["low"] = 102.0
        self.assertEqual(detect_wyckoff_events(bars, 10).state, "UNAVAILABLE")

    def test_non_string_timestamp_fails_closed(self):
        bars = make_bars()
        bars[-1]["close_time"] = None
        self.assertEqual(detect_wyckoff_events(bars, 10).state, "UNAVAILABLE")

    def test_naive_timestamp_fails_closed(self):
        bars = make_bars()
        bars[-1]["close_time"] = "2027-01-01T00:11:00"
        self.assertEqual(detect_wyckoff_events(bars, 10).state, "UNAVAILABLE")

    def test_non_monotonic_time_fails_closed(self):
        bars = make_bars()
        bars[-1]["close_time"] = bars[-2]["close_time"]
        self.assertEqual(detect_wyckoff_events(bars, 10).state, "UNAVAILABLE")

    def test_invalid_lookback_fails_closed(self):
        self.assertEqual(detect_wyckoff_events(make_bars(), 2).state, "UNAVAILABLE")

    def test_events_are_unrated_research_only(self):
        bars = make_bars()
        bars[-1].update(low=98.0, close=99.5)
        event = detect_wyckoff_events(bars, 10).events[-1]
        self.assertTrue(event.research_only)
        self.assertEqual(event.confidence, "UNRATED")


if __name__ == "__main__":
    unittest.main()
