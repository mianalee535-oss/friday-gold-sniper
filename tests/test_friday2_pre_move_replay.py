"""Tests for causal pre-move directional replay and future-only labels."""
import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_pre_move_replay import replay_pre_move_intelligence


def candles(rows, start=None, step_minutes=5):
    start = start or datetime(2026, 12, 1, tzinfo=timezone.utc)
    return [Candle((start + timedelta(minutes=step_minutes*i)).isoformat(), *row)
            for i, row in enumerate(rows)]


class PreMoveReplayTests(unittest.TestCase):
    def series(self, n=90):
        rows = []
        price = 2000.0
        for i in range(n):
            drift = 0.08 if i % 30 < 18 else -0.05
            op = price
            close = op + drift
            rows.append((op, max(op, close) + 0.25,
                         min(op, close) - 0.25, close))
            price = close
        return rows

    def test_replays_every_eligible_decision(self):
        rows = candles(self.series(90))
        out = replay_pre_move_intelligence(rows, horizon=12)
        self.assertEqual(out["status"], "MEASURED")
        self.assertEqual(out["decision_count"], 90 - 12 - 36 + 1)
        self.assertEqual(out["summary"]["measured_decisions"], out["decision_count"])
        self.assertFalse(out["actionable"])

    def test_future_mutation_cannot_change_decision_features(self):
        original = self.series(90)
        changed = list(original)
        for i in range(37, 90):
            op = changed[i][0]
            changed[i] = (op, op + 8, op - 0.1, op + 7)
        first = replay_pre_move_intelligence(candles(original), horizon=12)
        second = replay_pre_move_intelligence(candles(changed), horizon=12)
        a, b = first["records"][0], second["records"][0]
        for key in ("decision_time", "bias", "state", "bullish_evidence_score",
                    "bearish_evidence_score", "compression_ratio"):
            self.assertEqual(a[key], b[key])

    def test_future_labels_change_when_future_prices_change(self):
        original = self.series(90)
        changed = list(original)
        for i in range(37, 49):
            op = changed[i][0]
            changed[i] = (op, op + 5, op - 0.1, op + 4)
        a = replay_pre_move_intelligence(candles(original), horizon=12)["records"][0]
        b = replay_pre_move_intelligence(candles(changed), horizon=12)["records"][0]
        self.assertNotEqual(a["future_close_change_points"], b["future_close_change_points"])
        self.assertTrue(a["label_is_future_only"])

    def test_insufficient_forward_history_fails_closed(self):
        out = replay_pre_move_intelligence(candles(self.series(47)), horizon=12)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["decision_count"], 0)

    def test_rejects_boolean_or_invalid_parameters(self):
        with self.assertRaises(ValueError):
            replay_pre_move_intelligence(candles(self.series()), horizon=True)
        with self.assertRaises(ValueError):
            replay_pre_move_intelligence(candles(self.series()), lookback=3)

    def test_overlapping_future_labels_are_not_called_trade_results(self):
        out = replay_pre_move_intelligence(candles(self.series()), horizon=12)
        self.assertIn("overlapping horizons", out["summary"]["interpretation"])
        self.assertNotIn("expectancy", out["summary"])
        self.assertNotIn("win_rate", out["summary"])

    def test_monthly_summaries_are_separate_by_decision_month(self):
        rows = candles(self.series(120),
                       start=datetime(2026, 1, 31, 12, 0, tzinfo=timezone.utc),
                       step_minutes=15)
        out = replay_pre_move_intelligence(rows, horizon=4)
        self.assertEqual(set(out["monthly"]), {"2026-01", "2026-02"})
        self.assertEqual(sum(x["decision_count"] for x in out["monthly"].values()),
                         out["decision_count"])
        self.assertTrue(all(x["grouping"].startswith("decision_month")
                            for x in out["monthly"].values()))

    def test_rejects_non_chronological_candles(self):
        rows = candles(self.series(60))
        rows[40], rows[41] = rows[41], rows[40]
        with self.assertRaises(ValueError):
            replay_pre_move_intelligence(rows, horizon=8)

    def test_m15_spacing_is_supported_without_m5_assumption(self):
        rows = candles(self.series(60), step_minutes=15)
        out = replay_pre_move_intelligence(rows, horizon=8)
        self.assertEqual(out["status"], "MEASURED")
        self.assertTrue(out["timeframe_agnostic"])


if __name__ == "__main__":
    unittest.main()
