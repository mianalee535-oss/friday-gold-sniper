"""Tests for AURA's fail-closed market-data integrity gate."""
import unittest
from aura_market_data import validate_market_data


def candle(start="2027-01-01T08:00:00+04:00", **changes):
    from datetime import datetime, timedelta
    opened = datetime.fromisoformat(start)
    item = {
        "open_time": opened.isoformat(),
        "close_time": (opened + timedelta(minutes=15)).isoformat(),
        "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0,
        "volume": 10.0,
    }
    item.update(changes)
    return item


def validate(rows, **kwargs):
    options = {"instrument": "XAUUSD", "interval": "M15",
               "price_side": "BID", "as_of": "2027-01-01T08:30:00+04:00",
               "volume_provenance": "TICK"}
    options.update(kwargs)
    return validate_market_data(rows, **options)


class AURAMarketDataTests(unittest.TestCase):
    def test_valid_closed_candle_passes(self):
        result = validate([candle()])
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.accepted_candles, 1)

    def test_future_or_unclosed_candle_fails_closed(self):
        result = validate([candle()], as_of="2027-01-01T08:10:00+04:00")
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("not closed" in x for x in result.issues))

    def test_timestamp_that_overflows_utc_normalization_fails_closed(self):
        result = validate(
            [candle("0001-01-01T00:00:00+14:00")],
            as_of="2027-01-01T08:30:00+04:00")
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("invalid or timezone-naive timestamp" in issue
                            for issue in result.issues))

    def test_naive_timestamp_rejected(self):
        result = validate([candle("2027-01-01T08:00:00")])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_duplicate_open_time_rejected(self):
        result = validate([candle(), candle()])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("duplicate" in x for x in result.issues))

    def test_out_of_order_candles_rejected(self):
        result = validate([
            candle("2027-01-01T08:15:00+04:00"),
            candle("2027-01-01T08:00:00+04:00")])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_ohlc_inconsistency_rejected(self):
        result = validate([candle(high=100.5)])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_non_finite_price_rejected(self):
        result = validate([candle(close=float("nan"))])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_extremely_large_integer_ohlc_fails_closed_without_crashing(self):
        result = validate([candle(close=10 ** 1000)])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("finite" in issue for issue in result.issues))

    def test_extremely_large_integer_volume_fails_closed_without_crashing(self):
        result = validate([candle(volume=10 ** 1000)])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("volume" in issue for issue in result.issues))

    def test_wrong_interval_duration_rejected(self):
        result = validate([candle(close_time="2027-01-01T08:05:00+04:00")])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_missing_price_side_rejected(self):
        result = validate([candle()], price_side="")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_untrusted_volume_provenance_rejected(self):
        result = validate([candle()], volume_provenance="GUESS")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_overlapping_candles_rejected(self):
        second = candle("2027-01-01T08:10:00+04:00")
        result = validate([candle(), second])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("overlap" in x for x in result.issues))

    def test_empty_archive_rejected(self):
        self.assertEqual(validate([]).state, "UNAVAILABLE")

    def test_configured_gap_limit_accepts_within_limit(self):
        result = validate([candle(), candle("2027-01-01T08:30:00+04:00")],
                          max_gap_seconds=900,
                          as_of="2027-01-01T08:45:00+04:00")
        self.assertEqual(result.state, "VERIFIED")

    def test_configured_gap_limit_rejects_excessive_gap(self):
        result = validate([candle(), candle("2027-01-01T08:30:00+04:00")],
                          max_gap_seconds=899,
                          as_of="2027-01-01T08:45:00+04:00")
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("gap exceeds" in issue for issue in result.issues))

    def test_invalid_gap_limit_fails_closed(self):
        self.assertEqual(validate([candle()], max_gap_seconds=True).state, "UNAVAILABLE")

    def test_unhashable_metadata_fails_closed(self):
        result = validate([candle()], interval=["M15"])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unhashable_price_side_fails_closed(self):
        result = validate([candle()], price_side=["BID"])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unhashable_volume_provenance_fails_closed(self):
        result = validate([candle()], volume_provenance=["TICK"])
        self.assertEqual(result.state, "UNAVAILABLE")


    def test_oversized_generator_is_bounded_and_fails_closed(self):
        rows = (candle(f"2027-01-01T08:{minute:02d}:00+04:00")
                for minute in range(0, 60, 15))
        result = validate(rows, max_candles=3,
                          as_of="2027-01-01T09:00:00+04:00")
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("exceeds the 3-candle limit" in issue
                            for issue in result.issues))
        self.assertLessEqual(result.accepted_candles, 3)

    def test_invalid_candle_limit_fails_closed(self):
        result = validate([candle()], max_candles=True)
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("max_candles" in issue for issue in result.issues))

    def test_mapping_field_read_error_fails_closed_without_crashing(self):
        from collections.abc import Mapping

        class BrokenCandle(Mapping):
            def __iter__(self):
                return iter(("open_time", "close_time", "open", "high", "low", "close"))

            def __len__(self):
                return 6

            def __getitem__(self, key):
                raise RuntimeError("untrusted mapping failure")

            def get(self, key, default=None):
                raise RuntimeError("untrusted mapping failure")

        result = validate([BrokenCandle()])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("fields are not readable" in issue
                            for issue in result.issues))


if __name__ == "__main__":
    unittest.main()
