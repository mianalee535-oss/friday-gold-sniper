"""Tests for strict AURA historical OHLC CSV ingestion."""
import unittest
from aura_csv import import_candle_csv


HEADER = "open_time,close_time,open,high,low,close,volume\n"
ROW = "2027-01-01T00:00:00Z,2027-01-01T00:15:00Z,100,102,99,101,12\n"


def load(text, **overrides):
    args = {
        "instrument": "XAUUSD", "interval": "M15", "price_side": "MID",
        "as_of": "2027-01-01T00:15:00Z", "volume_provenance": "BROKER",
    }
    args.update(overrides)
    return import_candle_csv(text, **args)


class AURACSVTests(unittest.TestCase):
    def test_valid_csv_is_imported_and_verified(self):
        result = load(HEADER + ROW)
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.rows_read, 1)
        self.assertEqual(result.candles[0]["volume"], 12.0)

    def test_volume_column_is_optional(self):
        result = load("open_time,close_time,open,high,low,close\n" +
                      "2027-01-01T00:00:00Z,2027-01-01T00:15:00Z,100,102,99,101\n")
        self.assertEqual(result.state, "VERIFIED")
        self.assertNotIn("volume", result.candles[0])

    def test_missing_required_header_fails_closed(self):
        result = load("open_time,close_time,open,high,low\n" + ROW)
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_duplicate_header_fails_closed(self):
        result = load("open_time,close_time,open,high,low,close,close\n" + ROW)
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unknown_header_fails_closed(self):
        result = load(HEADER.replace("volume", "volume,spread") + ROW.replace(",12", ",12,1"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_invalid_numeric_price_fails_closed(self):
        result = load(HEADER + ROW.replace(",100,", ",bad,"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_non_finite_price_fails_closed(self):
        result = load(HEADER + ROW.replace(",100,", ",nan,"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_invalid_ohlc_fails_closed(self):
        result = load(HEADER + ROW.replace(",102,99,", ",98,99,"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_naive_timestamp_fails_closed(self):
        result = load(HEADER + ROW.replace("Z", ""))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_empty_csv_fails_closed(self):
        self.assertEqual(load("").state, "UNAVAILABLE")

    def test_invalid_price_side_fails_closed(self):
        result = load(HEADER + ROW, price_side="UNKNOWN")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_wrong_interval_duration_fails_closed(self):
        result = load(HEADER + ROW, interval="M5")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_empty_volume_is_not_invented(self):
        result = load(HEADER + ROW.replace(",12", ","))
        self.assertEqual(result.state, "VERIFIED")
        self.assertIsNone(result.candles[0]["volume"])


if __name__ == "__main__":
    unittest.main()
