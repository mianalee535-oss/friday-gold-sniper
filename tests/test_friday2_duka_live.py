"""Tests for the free Dukascopy latest-candle adapter."""
import json
import subprocess
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock
from pathlib import Path

from friday2_duka_live import fetch_dukascopy_payloads


class DukascopyLiveTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            label: [{
                "timestamp": 1798675200000,
                "open": 2000.0, "high": 2002.0,
                "low": 1998.0, "close": 2001.0,
            }]
            for label in ("M5", "M15", "H1", "H4")
        }

    def test_downloads_all_timeframes_and_normalizes_utc_timestamps(self):
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        now = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
        result = fetch_dukascopy_payloads(now, runner=runner)
        self.assertEqual(set(result), {"M5", "M15", "H1", "H4"})
        self.assertEqual(result["M5"][0]["datetime"], "2026-12-31T00:00:00+00:00")
        self.assertEqual(runner.call_args.kwargs["timeout"], 240)

    def test_rejects_naive_now(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            fetch_dukascopy_payloads(datetime(2026, 12, 31))

    def test_propagates_download_failure(self):
        runner = Mock(side_effect=subprocess.CalledProcessError(1, ["npx"]))
        with self.assertRaisesRegex(
            RuntimeError, "Dukascopy Node client failed \(exit 1\)"
        ):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=runner
            )

    def test_rejects_boolean_ohlc_value(self):
        self.payload["M5"][0]["open"] = True
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        with self.assertRaisesRegex(RuntimeError, "invalid open"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=runner
            )

    def test_rejects_empty_timeframe(self):
        self.payload["H4"] = []
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        with self.assertRaisesRegex(RuntimeError, "H4 returned no candles"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=runner
            )


    def test_accepts_timestamp_at_exact_future_tolerance(self):
        now = datetime(2026, 12, 31, 0, 0, 0, tzinfo=timezone.utc)
        self.payload["M5"][0]["timestamp"] = int(
            (now.timestamp() + 60) * 1000
        )
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        result = fetch_dukascopy_payloads(now, runner=runner)
        self.assertEqual(len(result["M5"]), 1)

    def test_rejects_timestamp_beyond_future_tolerance(self):
        now = datetime(2026, 12, 31, 0, 0, 0, 500000, tzinfo=timezone.utc)
        self.payload["M5"][0]["timestamp"] = int(
            (now.timestamp() + 61.0) * 1000
        )
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        with self.assertRaisesRegex(RuntimeError, "future candle timestamp"):
            fetch_dukascopy_payloads(now, runner=runner)

    def test_rejects_future_candle_timestamp(self):
        self.payload["M5"][0]["timestamp"] = 1798761600000
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
        with self.assertRaisesRegex(RuntimeError, "future candle timestamp"):
            fetch_dukascopy_payloads(now, runner=runner)

    def test_rejects_inconsistent_ohlc(self):
        self.payload["M5"][0]["low"] = 2003.0
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        with self.assertRaisesRegex(RuntimeError, "inconsistent OHLC"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc), runner=runner
            )

    def test_rejects_duplicate_candle_timestamps(self):
        self.payload["M5"].append(dict(self.payload["M5"][0]))
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))
        with self.assertRaisesRegex(RuntimeError, "duplicate candle timestamps"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc), runner=runner
            )


    def test_node_adapter_uses_stable_historical_endpoint(self):
        script = Path(__file__).resolve().parents[1] / "friday2_duka_live.mjs"
        source = script.read_text(encoding="utf-8")
        self.assertIn('import { getHistoricalRates }', source)
        self.assertNotIn("getRealTimeRates", source)
        self.assertNotIn("last: spec.", source)
        self.assertIn("dates: { from, to }", source)

    def test_node_adapter_allows_empty_holiday_buckets_but_retries_failures(self):
        script = Path(__file__).resolve().parents[1] / "friday2_duka_live.mjs"
        source = script.read_text(encoding="utf-8")
        self.assertIn("retryCount: 3", source)
        self.assertIn("retryOnEmpty: false", source)
        self.assertIn("retryCount: 3", source)
        self.assertIn("Empty daily buckets are normal", source)
        self.assertIn("failAfterRetryCount: true", source)


if __name__ == "__main__":
    unittest.main()
