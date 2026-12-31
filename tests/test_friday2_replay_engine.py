"""Tests for the real-engine replay adapter and fail-closed historical context."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from friday2_core import Candle
from friday2_replay_engine import evaluate_integrated_decision


class IntegratedReplayEngineTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 3, 12, 0, tzinfo=timezone.utc)
        self.rows = {
            tf: self._candles(self.now - timedelta(minutes=count * interval),
                              count, interval)
            for tf, count, interval in (
                ("M5", 30, 5), ("M15", 30, 15),
                ("H1", 30, 60), ("H4", 22, 240),
            )
        }

    @staticmethod
    def _candles(start, count, minutes):
        return [
            Candle((start + timedelta(minutes=i * minutes)).isoformat(),
                   2000.0 + i * 0.1, 2002.0 + i * 0.1,
                   1998.0 + i * 0.1, 2001.0 + i * 0.1)
            for i in range(count)
        ]

    def test_calls_all_four_real_engines_with_same_asof_data(self):
        candidate = {
            "status": "CANDIDATE", "direction": "BUY",
            "signal": {"direction": "BUY", "entry": 2001, "stop": 1999, "target1": 2004, "target2": 2005},
            "signal_id": "fixture",
        }
        with patch("friday2_replay_engine.analyze_xauusd_setup", return_value=candidate) as base, \
             patch("friday2_replay_engine.analyze_plan_a_setup", return_value={"status": "WAIT"}) as a, \
             patch("friday2_replay_engine.analyze_plan_b_setup", return_value={"status": "WAIT"}) as b, \
             patch("friday2_replay_engine.analyze_plan_c_setup", return_value={"status": "WAIT"}) as c, \
             patch("friday2_replay_engine.assess_market_chaos", return_value={"status": "CLEAR"}), \
             patch("friday2_replay_engine.detect_trap", return_value={"status": "CLEAR", "entry_block": False}):
            out = evaluate_integrated_decision(
                self.now, self.rows,
                {"session_status": "OPEN", "news_status": "CLEAR",
                 "news_checked_at": self.now.isoformat()},
            )
        expected = {k: self.rows[k] for k in ("M5", "M15", "H1")}
        for mocked in (base, a, b, c):
            self.assertEqual(mocked.call_args.args[0], expected)
        self.assertEqual(out["engine_execution"]["baseline"], "RAN")
        self.assertEqual(out["engine_execution"]["plan_a"], "RAN")
        self.assertEqual(out["engine_execution"]["plan_b"], "RAN")
        self.assertEqual(out["engine_execution"]["plan_c"], "RAN")
        self.assertTrue(out["eligible"])

    def test_missing_historical_session_context_fails_closed(self):
        with patch("friday2_replay_engine.analyze_xauusd_setup", return_value={"status": "WAIT"}), \
             patch("friday2_replay_engine.analyze_plan_a_setup", return_value={"status": "WAIT"}), \
             patch("friday2_replay_engine.analyze_plan_b_setup", return_value={"status": "WAIT"}), \
             patch("friday2_replay_engine.analyze_plan_c_setup", return_value={"status": "WAIT"}), \
             patch("friday2_replay_engine.assess_market_chaos", return_value={"status": "CLEAR"}), \
             patch("friday2_replay_engine.detect_trap", return_value={"status": "CLEAR", "entry_block": False}):
            out = evaluate_integrated_decision(self.now, self.rows, {})
        self.assertEqual(out["global_risk"]["status"], "UNAVAILABLE")
        self.assertFalse(out["eligible"])
        self.assertIsNone(out["selected_plan"])

    def test_invalid_context_or_time_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            evaluate_integrated_decision(datetime(2026, 1, 1), self.rows, {})
        with self.assertRaisesRegex(ValueError, "object"):
            evaluate_integrated_decision(self.now, self.rows, None)

    def test_missing_timeframe_is_rejected_before_engines(self):
        with self.assertRaisesRegex(ValueError, "M5, M15 and H1"):
            evaluate_integrated_decision(self.now, {"M5": self.rows["M5"]}, {})


if __name__ == "__main__":
    unittest.main()
