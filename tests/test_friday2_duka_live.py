"""Tests for the free Dukascopy latest-candle adapter."""
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from friday2_duka_live import fetch_dukascopy_payloads


class DukascopyLiveTests(unittest.TestCase):
    def test_downloads_all_timeframes_and_normalizes_utc_timestamps(self):
        calls = []

        def fake_runner(command, **kwargs):
            calls.append(command)
            directory = Path(command[command.index("-dir") + 1])
            name = command[command.index("-fn") + 1]
            (directory / f"{name}.json").write_text(json.dumps([{
                "timestamp": 1798761600000,
                "open": 2000.0, "high": 2002.0,
                "low": 1998.0, "close": 2001.0,
            }]), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "", "")

        now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
        result = fetch_dukascopy_payloads(now, runner=fake_runner)
        self.assertEqual(set(result), {"M5", "M15", "H1"})
        self.assertEqual(len(calls), 3)
        self.assertTrue(all("xauusd" in command for command in calls))
        self.assertEqual(result["M5"][0]["datetime"], "2027-01-01T00:00:00+00:00")

    def test_rejects_naive_now(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            fetch_dukascopy_payloads(datetime(2026, 12, 31))

    def test_propagates_download_failure(self):
        def fail(command, **kwargs):
            raise subprocess.CalledProcessError(1, command, stderr="network failure")

        with self.assertRaises(subprocess.CalledProcessError):
            fetch_dukascopy_payloads(
                datetime(2026, 12, 31, tzinfo=timezone.utc), runner=fail
            )


if __name__ == "__main__":
    unittest.main()
