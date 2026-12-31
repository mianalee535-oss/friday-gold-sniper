"""Strict replay archive loader tests."""
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone

from friday2_replay_data import parse_replay_dataset, load_replay_dataset


class ReplayDataLoaderTests(unittest.TestCase):
    def setUp(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.payload = {
            "schema_version": 1,
            "instrument": "XAUUSD",
            "timeframes": {},
        }
        for tf, minutes, count in (
            ("M5", 5, 4), ("M15", 15, 4),
            ("H1", 60, 4), ("H4", 240, 4),
        ):
            self.payload["timeframes"][tf] = {
                "source_id": "fixture-provider-export-2026-01",
                "price_side": "BID",
                "interval_minutes": minutes,
                "candles": [
                    {
                        "datetime": (start + timedelta(minutes=i * minutes)).isoformat(),
                        "open": 2000.0, "high": 2002.0,
                        "low": 1998.0, "close": 2001.0,
                    } for i in range(count)
                ],
            }

    def test_loads_all_four_series_and_preserves_provenance(self):
        candles, report = parse_replay_dataset(self.payload)
        self.assertEqual(set(candles), {"M5", "M15", "H1", "H4"})
        self.assertEqual(report["provenance"]["M5"]["price_side"], "BID")
        self.assertEqual(report["provenance"]["H4"]["source_id"],
                         "fixture-provider-export-2026-01")
        self.assertFalse(report["live_trading_approved"])

    def test_rejects_missing_timeframe(self):
        del self.payload["timeframes"]["H4"]
        with self.assertRaisesRegex(ValueError, "exactly M5"):
            parse_replay_dataset(self.payload)

    def test_rejects_wrong_instrument_and_schema(self):
        self.payload["instrument"] = "EURUSD"
        with self.assertRaisesRegex(ValueError, "XAUUSD"):
            parse_replay_dataset(self.payload)
        self.payload["instrument"] = "XAUUSD"
        self.payload["schema_version"] = 2
        with self.assertRaisesRegex(ValueError, "schema_version"):
            parse_replay_dataset(self.payload)

    def test_rejects_unknown_price_side(self):
        self.payload["timeframes"]["M5"]["price_side"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "not replay-eligible"):
            parse_replay_dataset(self.payload)

    def test_rejects_interval_mismatch_and_boolean_interval(self):
        self.payload["timeframes"]["M5"]["interval_minutes"] = 15
        with self.assertRaisesRegex(ValueError, "does not match"):
            parse_replay_dataset(self.payload)
        self.payload["timeframes"]["M5"]["interval_minutes"] = True
        with self.assertRaisesRegex(ValueError, "does not match"):
            parse_replay_dataset(self.payload)

    def test_rejects_duplicate_and_out_of_order_timestamps(self):
        rows = self.payload["timeframes"]["M5"]["candles"]
        rows[1]["datetime"] = rows[0]["datetime"]
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            parse_replay_dataset(self.payload)
        self.setUp()
        rows = self.payload["timeframes"]["M5"]["candles"]
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            parse_replay_dataset(self.payload)

    def test_rejects_naive_timestamp_and_boolean_price(self):
        self.payload["timeframes"]["M5"]["candles"][0]["datetime"] = "2026-01-01T00:00:00"
        with self.assertRaisesRegex(ValueError, "include a timezone"):
            parse_replay_dataset(self.payload)
        self.setUp()
        self.payload["timeframes"]["M5"]["candles"][0]["open"] = True
        with self.assertRaisesRegex(ValueError, "invalid open"):
            parse_replay_dataset(self.payload)

    def test_reports_gaps_without_assuming_session_closure(self):
        rows = self.payload["timeframes"]["M5"]["candles"]
        rows[2]["datetime"] = (datetime.fromisoformat(rows[1]["datetime"]) +
                               timedelta(minutes=15)).isoformat()
        rows[3]["datetime"] = (datetime.fromisoformat(rows[2]["datetime"]) +
                               timedelta(minutes=5)).isoformat()
        # Keep chronology valid while exposing a two-slot gap.
        candles, report = parse_replay_dataset(self.payload)
        coverage = report["coverage"]["M5"]
        self.assertEqual(coverage["gap_count"], 1)
        self.assertEqual(coverage["gaps"][0]["missing_interval_slots"], 2)
        self.assertIn("NOT_ASSESSED", report["session_interpretation"])

    def test_local_file_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "archive.json"
            path.write_text(json.dumps(self.payload), encoding="utf-8")
            candles, report = load_replay_dataset(path)
            self.assertEqual(len(candles["M5"]), 4)
            self.assertEqual(report["instrument"], "XAUUSD")

    def test_invalid_json_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{bad", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "valid JSON"):
                load_replay_dataset(path)


if __name__ == "__main__":
    unittest.main()
