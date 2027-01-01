import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from friday2_positions import (
    load_positions, record_monitoring, register_position, save_positions,
)


class PositionJournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "positions.json"
        self.now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def register(self):
        return register_position(self.path, "a" * 16, "BUY",
                                 2000.0, 1995.0, 2007.5, 2010.0, self.now)

    def test_register_and_restart_duplicate(self):
        first = self.register()
        second = self.register()
        self.assertEqual(first["status"], "REGISTERED")
        self.assertEqual(second["status"], "DUPLICATE")
        self.assertEqual(len(load_positions(self.path)["positions"]), 1)

    def test_reused_id_with_changed_levels_fails(self):
        self.register()
        with self.assertRaises(ValueError):
            register_position(self.path, "a" * 16, "BUY",
                              2001.0, 1995.0, 2007.5, 2010.0, self.now)

    def test_tp1_event_persisted_and_deduplicated_after_reload(self):
        self.register()
        result = {"status": "TP1_PARTIAL_ALERT", "partial_profit": True,
                  "event_candle": "2026-12-31T12:05:00+00:00"}
        first = record_monitoring(self.path, "a" * 16, result, self.now)
        second = record_monitoring(self.path, "a" * 16, result, self.now)
        self.assertEqual(first["status"], "UPDATED")
        self.assertEqual(second["status"], "NO_NEW_EVENT")
        saved = load_positions(self.path)["positions"][0]
        self.assertTrue(saved["partial_taken"])
        self.assertEqual(len(saved["events"]), 1)

    def test_stop_event_is_terminal_and_overrides_partial(self):
        self.register()
        record_monitoring(self.path, "a" * 16,
            {"status": "TP1_PARTIAL_ALERT", "partial_profit": True,
             "event_candle": "candle-1"}, self.now)
        result = record_monitoring(self.path, "a" * 16,
            {"status": "STOP_TOUCHED", "stop_touched": True,
             "partial_profit": True, "event_candle": "candle-2"}, self.now)
        self.assertEqual(result["position"]["status"], "STOP_TOUCHED")
        terminal = record_monitoring(self.path, "a" * 16,
            {"status": "REVERSAL_WARNING", "reversal_risk": True,
             "event_candle": "candle-3"}, self.now)
        self.assertEqual(terminal["status"], "TERMINAL")

    def test_tp2_is_terminal(self):
        self.register()
        result = record_monitoring(self.path, "a" * 16,
            {"status": "TP2_TOUCHED", "tp2_touched": True,
             "event_candle": "candle-2"}, self.now)
        self.assertEqual(result["position"]["status"], "TP2_TOUCHED")

    def test_invalid_order_and_naive_time_rejected(self):
        with self.assertRaises(ValueError):
            register_position(self.path, "b" * 16, "BUY",
                              2000, 2001, 2007, 2010, self.now)
        with self.assertRaises(ValueError):
            register_position(self.path, "b" * 16, "BUY",
                              2000, 1995, 2007, 2010,
                              datetime(2026, 12, 31))

    def test_corrupt_history_fails_closed(self):
        self.path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_positions(self.path)

    def test_invalid_state_not_written(self):
        with self.assertRaises(ValueError):
            save_positions(self.path, {"schema_version": 999, "positions": []})
        self.assertFalse(self.path.exists())

    def test_invalid_last_checked_timestamp_is_rejected_on_load(self):
        self.register()
        state = load_positions(self.path)
        state["positions"][0]["last_checked"] = "not-a-timestamp"
        with self.assertRaisesRegex(ValueError, "last_checked"):
            save_positions(self.path, state)

    def test_naive_last_checked_timestamp_is_rejected_on_load(self):
        self.register()
        state = load_positions(self.path)
        state["positions"][0]["last_checked"] = "2026-12-31T12:05:00"
        with self.assertRaisesRegex(ValueError, "last_checked"):
            save_positions(self.path, state)

    def test_valid_last_checked_timestamp_is_normalized_to_utc(self):
        self.register()
        state = load_positions(self.path)
        state["positions"][0]["last_checked"] = "2026-12-31T13:05:00+01:00"
        save_positions(self.path, state)
        self.assertEqual(load_positions(self.path)["positions"][0]["last_checked"],
                         "2026-12-31T12:05:00+00:00")

    def test_unknown_position_and_bad_status_rejected(self):
        with self.assertRaises(KeyError):
            record_monitoring(self.path, "f" * 16, {"status": "MONITOR"}, self.now)
        self.register()
        with self.assertRaises(ValueError):
            record_monitoring(self.path, "a" * 16, {"status": "UNKNOWN"}, self.now)


if __name__ == "__main__":
    unittest.main()
