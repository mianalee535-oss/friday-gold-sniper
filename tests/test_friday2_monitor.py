import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from friday2_monitor import monitor_open_positions
from friday2_positions import register_position, load_positions


class PositionMonitorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "positions.json"
        self.now = datetime(2026, 12, 31, 12, 15, tzinfo=timezone.utc)
        register_position(self.path, "a" * 16, "BUY",
                          2000.0, 1995.0, 2005.0, 2010.0,
                          datetime(2026, 12, 31, 11, 55, tzinfo=timezone.utc))

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def candle(stamp, open_, high, low, close):
        return {"datetime": stamp, "open": open_, "high": high,
                "low": low, "close": close}

    def test_tp1_event_is_recorded_and_old_candles_not_replayed(self):
        raw = [
            self.candle("2026-12-31T12:00:00+00:00", 2000, 2006, 1999, 2004),
            self.candle("2026-12-31T12:05:00+00:00", 2004, 2004, 2001, 2002),
        ]
        first = monitor_open_positions(self.path, raw, self.now)
        self.assertEqual(first["positions"][0]["monitor_status"], "TP1_PARTIAL_ALERT")
        saved = load_positions(self.path)["positions"][0]
        self.assertTrue(saved["partial_taken"])
        self.assertEqual(saved["events"][0]["event_type"], "TP1_PARTIAL_ALERT")
        self.assertEqual(saved["last_checked"], "2026-12-31T12:05:00+00:00")
        second = monitor_open_positions(self.path, raw, self.now)
        self.assertEqual(second["status"], "NO_OPEN_POSITIONS_OR_NEW_CANDLES")
        self.assertEqual(len(load_positions(self.path)["positions"][0]["events"]), 1)

    def test_tp1_then_stop_in_same_batch_preserves_both_events(self):
        raw = [
            self.candle("2026-12-31T12:00:00+00:00", 2000, 2006, 1999, 2004),
            self.candle("2026-12-31T12:05:00+00:00", 2000, 2001, 1994, 1996),
        ]
        result = monitor_open_positions(self.path, raw, self.now)
        saved = load_positions(self.path)["positions"][0]
        self.assertEqual(result["positions"][0]["monitor_status"], "STOP_TOUCHED")
        self.assertEqual(saved["status"], "STOP_TOUCHED")
        self.assertTrue(saved["partial_taken"])
        self.assertEqual(
            [e["event_type"] for e in saved["events"]],
            ["TP1_PARTIAL_ALERT", "STOP_TOUCHED"],
        )
        self.assertEqual(saved["events"][0]["event_time"], self.now.isoformat())

    def test_terminal_position_is_not_reprocessed(self):
        raw = [self.candle("2026-12-31T12:00:00+00:00", 2000, 2001, 1994, 1996)]
        monitor_open_positions(self.path, raw, self.now)
        again = monitor_open_positions(self.path, raw, self.now)
        self.assertEqual(again["status"], "NO_OPEN_POSITIONS_OR_NEW_CANDLES")

    def test_requires_timezone_aware_scan_time(self):
        with self.assertRaises(ValueError):
            monitor_open_positions(self.path, [], datetime(2026, 12, 31, 12, 15))


if __name__ == "__main__":
    unittest.main()
