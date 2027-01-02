"""Tests for converting Dukascopy JSON candles into F.R.I.D.A.Y. archives."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from friday2_duka_import import convert_rows, convert_files, build_replay_archive
from friday2_replay_data import parse_replay_dataset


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

    def test_invalid_ohlc_geometry_is_rejected(self):
        row = {"timestamp": 1767225600000, "open": 2,
               "high": 3, "low": 4, "close": 2}
        with self.assertRaisesRegex(ValueError, "inconsistent OHLC"):
            convert_rows([row], "M5")

    def test_four_timeframes_convert_to_strict_replay_archive(self):
        start = 1767225600000
        with tempfile.TemporaryDirectory() as directory:
            paths = {}
            for tf, minutes in (("M5", 5), ("M15", 15), ("H1", 60), ("H4", 240)):
                path = Path(directory) / f"{tf}.json"
                path.write_text(json.dumps([{
                    "timestamp": start,
                    "open": 2000.0, "high": 2002.0,
                    "low": 1998.0, "close": 2001.0,
                }]), encoding="utf-8")
                paths[tf] = str(path)
            series = convert_files(paths["M5"], paths["M15"], paths["H1"], paths["H4"])
            archive = build_replay_archive(series, "dukascopy-node@1.52.0:XAUUSD:BID")
            candles, report = parse_replay_dataset(archive)
            self.assertEqual(set(candles), {"M5", "M15", "H1", "H4"})
            self.assertEqual(report["provenance"]["H4"]["price_side"], "BID")
            self.assertEqual(report["provenance"]["M5"]["source_id"],
                             "dukascopy-node@1.52.0:XAUUSD:BID")

    def test_replay_archive_rejects_missing_h4(self):
        series = {tf: [{"datetime": "2026-01-01T00:00:00+00:00",
                        "open": 2, "high": 3, "low": 1, "close": 2}]
                  for tf in ("M5", "M15", "H1")}
        with self.assertRaisesRegex(ValueError, "exactly M5"):
            build_replay_archive(series)

    def test_replay_archive_rejects_unverified_price_side(self):
        series = {tf: [{"datetime": "2026-01-01T00:00:00+00:00",
                        "open": 2, "high": 3, "low": 1, "close": 2}]
                  for tf in ("M5", "M15", "H1", "H4")}
        with self.assertRaisesRegex(ValueError, "price_side"):
            build_replay_archive(series, price_side="UNKNOWN")


if __name__ == "__main__":
    unittest.main()
