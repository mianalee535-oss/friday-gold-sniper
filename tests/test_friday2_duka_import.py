"""Tests for converting Dukascopy JSON candles into the backtest schema."""
import unittest
from datetime import datetime, timezone

from friday2_duka_import import convert_rows


class DukascopyImportTests(unittest.TestCase):
    def test_epoch_milliseconds_are_converted_to_utc_iso(self):
        rows = [{"timestamp": 1767225600000, "open": 2000.0,
                 "high": 2002.0, "low": 1998.0, "close": 2001.0}]
        converted = convert_rows(rows, "M5")
        self.assertEqual(converted[0]["datetime"], "2026-01-01T00:00:00+00:00")

    def test_rows_are_sorted_chronologically(self):
        rows = [
            {"timestamp": 1767225900000, "open": 2, "high": 3, "low": 1, "close": 2},
            {"timestamp": 1767225600000, "open": 2, "high": 3, "low": 1, "close": 2},
        ]
        converted = convert_rows(rows, "M5")
        self.assertLess(converted[0]["datetime"], converted[1]["datetime"])

    def test_duplicate_timestamps_are_rejected(self):
        row = {"timestamp": 1767225600000, "open": 2, "high": 3, "low": 1, "close": 2}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            convert_rows([row, row], "M5")

    def test_naive_string_timestamp_is_rejected(self):
        row = {"timestamp": "2026-01-01T00:00:00", "open": 2,
               "high": 3, "low": 1, "close": 2}
        with self.assertRaisesRegex(ValueError, "timezone"):
            convert_rows([row], "M5")

    def test_boolean_price_is_rejected(self):
        row = {"timestamp": 1767225600000, "open": True,
               "high": 3, "low": 1, "close": 2}
        with self.assertRaisesRegex(ValueError, "open"):
            convert_rows([row], "M5")


if __name__ == "__main__":
    unittest.main()
