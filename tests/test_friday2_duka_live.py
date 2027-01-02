"""Tests for the free Dukascopy M1-to-MTF candle adapter."""
import json
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from friday2_duka_live import fetch_dukascopy_payloads


class DukascopyLiveTests(unittest.TestCase):
    def setUp(self):
        start_ms = 1798675200000  # 2026-12-31 00:00:00 UTC
        self.payload = {
            "M1": [{
                "timestamp": start_ms + i * 60_000,
                "open": 2000.0 + i * 0.01,
                "high": 2002.0 + i * 0.01,
                "low": 1998.0 + i * 0.01,
                "close": 2001.0 + i * 0.01,
            } for i in range(240)]
        }

    def runner(self):
        return Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(self.payload), ""
        ))

    def test_downloads_m1_and_builds_all_complete_timeframes(self):
        runner = self.runner()
        now = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
        result = fetch_dukascopy_payloads(now, runner=runner)
        self.assertEqual(set(result), {"M5", "M15", "H1", "H4"})
        self.assertEqual([len(result[key]) for key in ("M5", "M15", "H1", "H4")],
                         [48, 16, 4, 1])
        self.assertEqual(result["M5"][0]["datetime"], "2026-12-31T00:00:00+00:00")
        self.assertEqual(result["H4"][0]["datetime"], "2026-12-31T00:00:00+00:00")
        self.assertAlmostEqual(result["M5"][0]["open"], 2000.0)
        self.assertAlmostEqual(result["M5"][0]["high"], 2002.04)
        self.assertAlmostEqual(result["M5"][0]["low"], 1998.0)
        self.assertAlmostEqual(result["M5"][0]["close"], 2001.04)
        self.assertEqual(runner.call_args.kwargs["timeout"], 240)


    def test_missing_minute_drops_only_affected_buckets_and_keeps_later_complete_bars(self):
        start_ms = 1798675200000
        rows = [{
            "timestamp": start_ms + i * 60_000,
            "open": 2000.0 + i * 0.01,
            "high": 2002.0 + i * 0.01,
            "low": 1998.0 + i * 0.01,
            "close": 2001.0 + i * 0.01,
        } for i in range(480)]
        rows.pop(6)
        payload = {"M1": rows}
        runner = Mock(return_value=subprocess.CompletedProcess(
            ["node"], 0, json.dumps(payload), ""
        ))
        result = fetch_dukascopy_payloads(
            datetime(2027, 1, 1, tzinfo=timezone.utc), runner=runner
        )
        self.assertEqual(len(result["M5"]), 95)
        self.assertEqual(len(result["M15"]), 31)
        self.assertEqual(len(result["H1"]), 7)
        self.assertEqual(len(result["H4"]), 1)
        self.assertEqual(
            result["H4"][0]["datetime"], "2026-12-31T04:00:00+00:00"
        )

    def test_rejects_naive_now(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            fetch_dukascopy_payloads(datetime(2026, 12, 31))

    def test_propagates_download_failure(self):
        runner = Mock(side_effect=subprocess.CalledProcessError(1, ["node"]))
        with self.assertRaisesRegex(
            RuntimeError, "Dukascopy Node client failed \\(exit 1\\)"
        ):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=runner
            )

    def test_rejects_empty_m1_source(self):
        self.payload["M1"] = []
        with self.assertRaisesRegex(RuntimeError, "M1 returned no candles"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_rejects_boolean_ohlc_value(self):
        self.payload["M1"][0]["open"] = True
        with self.assertRaisesRegex(RuntimeError, "invalid open"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_accepts_timestamp_at_exact_future_tolerance(self):
        now = datetime(2026, 12, 31, 3, 58, tzinfo=timezone.utc)
        result = fetch_dukascopy_payloads(now, runner=self.runner())
        self.assertEqual(len(result["M5"]), 48)

    def test_rejects_timestamp_beyond_future_tolerance(self):
        now = datetime(2026, 12, 31, 3, 57, 59, tzinfo=timezone.utc)
        with self.assertRaisesRegex(RuntimeError, "future candle timestamp"):
            fetch_dukascopy_payloads(now, runner=self.runner())

    def test_rejects_future_candle_timestamp(self):
        self.payload["M1"][-1]["timestamp"] = 1798761600000
        now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
        with self.assertRaisesRegex(RuntimeError, "future candle timestamp"):
            fetch_dukascopy_payloads(now, runner=self.runner())

    def test_rejects_inconsistent_ohlc(self):
        self.payload["M1"][0]["low"] = 2003.0
        with self.assertRaisesRegex(RuntimeError, "inconsistent OHLC"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_rejects_duplicate_candle_timestamps(self):
        self.payload["M1"].append(dict(self.payload["M1"][-1]))
        with self.assertRaisesRegex(RuntimeError, "duplicate candle timestamps"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_rejects_out_of_order_m1_source(self):
        self.payload["M1"][10], self.payload["M1"][11] = (
            self.payload["M1"][11], self.payload["M1"][10]
        )
        with self.assertRaisesRegex(RuntimeError, "out-of-order"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_missing_source_minute_is_never_filled(self):
        self.payload["M1"].pop(5)
        with self.assertRaisesRegex(RuntimeError, "H4 has no complete candles"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_node_adapter_uses_single_stable_m1_request(self):
        script = Path(__file__).resolve().parents[1] / "friday2_duka_live.mjs"
        source = script.read_text(encoding="utf-8")
        self.assertIn('import { getHistoricalRates }', source)
        self.assertNotIn("getRealTimeRates", source)
        self.assertIn('timeframe: "m1"', source)
        self.assertIn("ignoreFlats: false", source)

    def test_node_adapter_retries_failed_requests_but_allows_holiday_buckets(self):
        script = Path(__file__).resolve().parents[1] / "friday2_duka_live.mjs"
        source = script.read_text(encoding="utf-8")
        self.assertIn("retryCount: 3", source)
        self.assertIn("retryOnEmpty: false", source)
        self.assertIn("weekend/holiday periods", source)


    def test_rejects_extreme_integer_timestamp_without_overflow(self):
        self.payload["M1"][0]["timestamp"] = 10 ** 1000
        with self.assertRaisesRegex(RuntimeError, "invalid timestamp"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_rejects_extreme_integer_price_without_overflow(self):
        self.payload["M1"][0]["open"] = 10 ** 1000
        with self.assertRaisesRegex(RuntimeError, "invalid open"):
            fetch_dukascopy_payloads(
                datetime(2027, 1, 1, tzinfo=timezone.utc), runner=self.runner()
            )

    def test_rejects_now_that_cannot_normalize_to_utc(self):
        extreme_now = datetime.min.replace(
            tzinfo=timezone(timedelta(hours=14))
        )
        with self.assertRaisesRegex(ValueError, "cannot be normalized to UTC"):
            fetch_dukascopy_payloads(extreme_now, runner=self.runner())


if __name__ == "__main__":
    unittest.main()
