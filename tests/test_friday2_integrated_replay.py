"""Sequential integrated replay runner tests."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from friday2_core import Candle
from friday2_integrated_replay import run_integrated_replay


class IntegratedReplayRunnerTests(unittest.TestCase):
    def setUp(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data = {
            "M5": [
                Candle((start + timedelta(minutes=i * 5)).isoformat(),
                       2000, 2002, 1998, 2001) for i in range(4)
            ],
            "M15": [
                Candle((start + timedelta(minutes=i * 15)).isoformat(),
                       2000, 2002, 1998, 2001) for i in range(2)
            ],
            "H1": [
                Candle((start + timedelta(hours=i)).isoformat(),
                       2000, 2002, 1998, 2001) for i in range(2)
            ],
            "H4": [
                Candle((start + timedelta(hours=i * 4)).isoformat(),
                       2000, 2002, 1998, 2001) for i in range(2)
            ],
        }

    def test_runs_sequentially_and_keeps_replay_local_deduplication(self):
        seen_inputs = []
        calls = []
        def fake_engine(now, asof, context, seen_signal_ids):
            seen_inputs.append(list(seen_signal_ids))
            calls.append((now, {tf: len(rows) for tf, rows in asof.items()}))
            return {
                "eligible": True,
                "selected_plan": "baseline",
                "plans": {"baseline": {"signal_id": "one-signal"}},
            }
        with patch("friday2_integrated_replay.evaluate_integrated_decision",
                   side_effect=fake_engine):
            out = run_integrated_replay(
                self.data,
                lambda _now: {
                    "session_status": "OPEN", "news_status": "CLEAR",
                    "news_checked_at": _now.isoformat(),
                },
            )
        self.assertEqual(out["decision_count"], 4)
        self.assertEqual(out["eligible_decision_count"], 4)
        self.assertEqual(out["replay_local_seen_signal_count"], 1)
        self.assertEqual(seen_inputs, [[], ["one-signal"], ["one-signal"], ["one-signal"]])
        self.assertEqual(calls[0][1]["M5"], 1)
        self.assertFalse(out["live_trading_approved"])

    def test_missing_context_is_passed_as_empty_and_fails_closed_in_engine(self):
        captured = []
        def fake_engine(now, asof, context, seen_signal_ids):
            captured.append(context)
            return {"eligible": False, "selected_plan": None, "plans": {}}
        with patch("friday2_integrated_replay.evaluate_integrated_decision",
                   side_effect=fake_engine):
            out = run_integrated_replay(self.data, lambda _now: None)
        self.assertEqual(len(captured), 4)
        self.assertTrue(all(context == {} for context in captured))
        self.assertEqual(out["eligible_decision_count"], 0)

    def test_non_object_context_rejected(self):
        with patch("friday2_integrated_replay.evaluate_integrated_decision",
                   return_value={"eligible": False, "selected_plan": None, "plans": {}}):
            with self.assertRaisesRegex(ValueError, "return an object"):
                run_integrated_replay(self.data, lambda _now: "CLEAR")


    def test_exit_simulation_uses_only_m5_bars_after_signal_close(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.data["M5"] = [
            Candle((start + timedelta(minutes=0)).isoformat(), 2000, 2002, 1998, 2001),
            Candle((start + timedelta(minutes=5)).isoformat(), 2000, 2021, 1995, 2018),
            Candle((start + timedelta(minutes=10)).isoformat(), 2018, 2022, 2017, 2020),
            Candle((start + timedelta(minutes=15)).isoformat(), 2020, 2021, 2019, 2020),
        ]
        calls = []
        def fake_engine(now, asof, context, seen_signal_ids):
            calls.append(now)
            if len(calls) > 1:
                return {"eligible": False, "selected_plan": None, "plans": {}}
            return {
                "eligible": True, "selected_plan": "baseline",
                "plans": {"baseline": {
                    "signal_id": "exit-one",
                    "signal": {
                        "timeframe": "M5", "candle_time": asof["M5"][-1].time,
                        "direction": "BUY", "entry": 2000, "stop": 1990,
                        "target1": 2015, "target2": 2020,
                    },
                }},
            }
        with patch("friday2_integrated_replay.evaluate_integrated_decision",
                   side_effect=fake_engine):
            out = run_integrated_replay(
                self.data,
                lambda now: {"session_status": "OPEN", "news_status": "CLEAR",
                             "news_checked_at": now.isoformat()},
            )
        self.assertEqual(out["exit_simulation"]["signal_count"], 1)
        self.assertEqual(out["exit_simulation"]["closed_count"], 1)
        self.assertEqual(out["exit_simulation"]["outcomes"][0]["outcome"]["status"], "TP2")
        self.assertEqual(out["exit_simulation"]["outcomes"][0]["outcome"]["realized_r"], 1.75)

    def test_blocked_decision_does_not_run_exit_simulation(self):
        with patch("friday2_integrated_replay.evaluate_integrated_decision",
                   return_value={"eligible": False, "selected_plan": None, "plans": {}}):
            out = run_integrated_replay(self.data, lambda _now: None)
        self.assertEqual(out["exit_simulation"]["signal_count"], 0)
        self.assertEqual(out["exit_simulation"]["gross_realized_r_sum"], 0.0)

    def test_context_provider_required(self):
        with self.assertRaisesRegex(ValueError, "must be callable"):
            run_integrated_replay(self.data, None)


if __name__ == "__main__":
    unittest.main()
