"""Tests for auditable conservative OHLC exit simulation."""
import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_exit_simulation import simulate_exit_path


START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def bar(minutes, high, low, open_=2000.0, close=2000.0):
    return Candle((START + timedelta(minutes=minutes)).isoformat(),
                  open_, high, low, close)


def signal(direction="BUY"):
    if direction == "BUY":
        return {"direction": "BUY", "entry": 2000.0, "stop": 1990.0,
                "target1": 2015.0, "target2": 2020.0,
                "candle_time": START.isoformat()}
    return {"direction": "SELL", "entry": 2000.0, "stop": 2010.0,
            "target1": 1985.0, "target2": 1980.0,
            "candle_time": START.isoformat()}


class ExitSimulationTests(unittest.TestCase):
    def test_tp1_then_tp2_books_partial_and_remainder(self):
        out = simulate_exit_path(signal(), [bar(5, 2021, 1995)])
        self.assertEqual(out["status"], "TP2")
        self.assertTrue(out["tp1_taken"])
        self.assertEqual([e["type"] for e in out["events"]], ["TP1", "TP2"])
        self.assertEqual(out["realized_r"], 1.75)
        self.assertEqual(out["remaining_fraction"], 0.0)

    def test_tp1_then_stop_loses_only_remaining_fraction(self):
        out = simulate_exit_path(signal(), [
            bar(5, 2016, 1995), bar(10, 2005, 1989)
        ])
        self.assertEqual(out["status"], "TP1_THEN_STOP")
        self.assertEqual(out["realized_r"], 0.25)
        self.assertEqual(out["events"][-1]["fraction"], 0.5)

    def test_stop_wins_same_candle_ambiguity_even_if_targets_touched(self):
        out = simulate_exit_path(signal(), [bar(5, 2025, 1985)])
        self.assertEqual(out["status"], "STOP")
        self.assertEqual(out["realized_r"], -1.0)
        self.assertEqual(len(out["events"]), 1)
        self.assertEqual(out["events"][0]["reason"], "STOP_FIRST_OHLC_AMBIGUITY")

    def test_sell_side_tp1_and_tp2(self):
        out = simulate_exit_path(signal("SELL"), [bar(5, 2005, 1979)])
        self.assertEqual(out["status"], "TP2")
        self.assertEqual(out["realized_r"], 1.75)

    def test_open_horizon_preserves_partial_realized_r_and_remainder(self):
        out = simulate_exit_path(signal(), [bar(5, 2016, 1995)])
        self.assertEqual(out["status"], "OPEN")
        self.assertEqual(out["realized_r"], 0.75)
        self.assertEqual(out["remaining_fraction"], 0.5)

    def test_rejects_candle_at_or_before_signal_time(self):
        with self.assertRaisesRegex(ValueError, "start after the signal M5 candle closes"):
            simulate_exit_path(signal(), [bar(0, 2005, 1995)])
        with self.assertRaisesRegex(ValueError, "start after the signal M5 candle closes"):
            simulate_exit_path(signal(), [bar(-5, 2005, 1995)])

    def test_rejects_duplicate_future_candle_timestamps(self):
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            simulate_exit_path(signal(), [bar(5, 2005, 1995), bar(5, 2006, 1994)])

    def test_rejects_out_of_order_future_candles(self):
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            simulate_exit_path(signal(), [bar(10, 2005, 1995), bar(5, 2005, 1995)])

    def test_rejects_naive_signal_timestamp(self):
        bad = dict(signal(), candle_time="2026-01-01T00:00:00")
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            simulate_exit_path(bad, [])

    def test_rejects_invalid_levels_and_partial_fraction(self):
        bad = dict(signal(), target2=2010.0)
        with self.assertRaisesRegex(ValueError, "BUY levels"):
            simulate_exit_path(bad, [])
        for fraction in (0, 1, True, float("nan")):
            with self.subTest(fraction=fraction):
                with self.assertRaises(ValueError):
                    simulate_exit_path(signal(), [], fraction)

    def test_rejects_invalid_future_ohlc(self):
        malformed = Candle((START + timedelta(minutes=5)).isoformat(),
                           2000, 1990, 1980, 2001)
        with self.assertRaisesRegex(ValueError, "invalid OHLC"):
            simulate_exit_path(signal(), [malformed])

    def test_rejects_non_positive_signal_levels(self):
        bad = dict(signal(), entry=-2000.0, stop=-2010.0,
                   target1=-1985.0, target2=-1980.0)
        with self.assertRaisesRegex(ValueError, "strictly positive"):
            simulate_exit_path(bad, [])

    def test_invalid_ohlc_after_a_gap_is_not_hidden_by_gap_status(self):
        malformed = Candle((START + timedelta(minutes=15)).isoformat(),
                           2000.0, 1990.0, 1980.0, 2001.0)
        with self.assertRaisesRegex(ValueError, "invalid OHLC"):
            simulate_exit_path(signal(), [
                bar(10, 2025, 1995),
                malformed,
            ])

    def test_marks_execution_model_as_not_broker_execution(self):
        out = simulate_exit_path(signal(), [])
        self.assertEqual(out["execution_model"],
                         "IDEALIZED_OHLC_R_ONLY_NOT_BROKER_EXECUTION")


    def test_gap_after_signal_close_is_unavailable_not_open(self):
        out = simulate_exit_path(signal(), [bar(10, 2025, 1995)])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["reason"],
                         "M5 archive has a timestamp gap; session closure is not attested")
        self.assertEqual(out["coverage_gap"]["elapsed_minutes"], 10)
        self.assertEqual(out["events"], [])

    def test_gap_after_tp1_preserves_partial_result_but_blocks_final_outcome(self):
        out = simulate_exit_path(signal(), [
            bar(5, 2016, 1995), bar(15, 2005, 1995)
        ])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertTrue(out["tp1_taken"])
        self.assertEqual(out["realized_r"], 0.75)
        self.assertEqual(out["remaining_fraction"], 0.5)
        self.assertEqual([event["type"] for event in out["events"]], ["TP1"])
        self.assertEqual(out["coverage_gap"]["elapsed_minutes"], 10)


if __name__ == "__main__":
    unittest.main()
