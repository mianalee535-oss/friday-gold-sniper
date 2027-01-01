"""Tests for no-lookahead Radar prediction outcome auditing."""
import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_radar_validation import audit_prediction_outcomes


def candles(rows):
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    return [Candle((start + timedelta(minutes=5*i)).isoformat(), *row)
            for i, row in enumerate(rows)]


def prediction(**updates):
    item = {"id": "p1", "issued_at": "2027-01-01T00:00:00+00:00",
            "direction": "UP", "entry": 100, "stop": 98, "target": 104,
            "horizon_bars": 2}
    item.update(updates)
    return item


class RadarValidationTests(unittest.TestCase):
    def test_target_hit_on_later_bar(self):
        rows = [(100,101,99,100), (100,105,99,104), (104,105,103,104)]
        out = audit_prediction_outcomes(candles(rows), [prediction()])
        self.assertEqual(out["outcomes"][0]["outcome"], "HIT_TARGET")
        self.assertEqual(out["summary"]["target_rate_among_resolved"], 1.0)

    def test_stop_hit_on_later_bar(self):
        rows = [(100,101,99,100), (100,101,97,98), (98,99,97,98)]
        out = audit_prediction_outcomes(candles(rows), [prediction()])
        self.assertEqual(out["outcomes"][0]["outcome"], "HIT_STOP")

    def test_same_bar_target_and_stop_is_ambiguous(self):
        rows = [(100,101,99,100), (100,105,97,100), (100,101,99,100)]
        out = audit_prediction_outcomes(candles(rows), [prediction()])
        self.assertEqual(out["outcomes"][0]["outcome"], "AMBIGUOUS")
        self.assertEqual(out["summary"]["resolved_directional"], 0)
        self.assertIsNone(out["summary"]["target_rate_among_resolved"])

    def test_future_prediction_is_rejected(self):
        out = audit_prediction_outcomes(candles([(100,101,99,100)]*3),
                                        [prediction(issued_at="2027-01-01T01:00:00+00:00")])
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_incomplete_horizon_is_not_counted_as_loss_or_win(self):
        out = audit_prediction_outcomes(candles([(100,101,99,100)]*2),
                                        [prediction(horizon_bars=3)])
        self.assertEqual(out["outcomes"][0]["outcome"], "INCOMPLETE")
        self.assertEqual(out["summary"]["resolved_directional"], 0)

    def test_down_prediction_uses_mirrored_barriers(self):
        rows = [(100,101,99,100), (100,101,95,96), (96,97,95,96)]
        item = prediction(direction="DOWN", entry=100, stop=102, target=96)
        out = audit_prediction_outcomes(candles(rows), [item])
        self.assertEqual(out["outcomes"][0]["outcome"], "HIT_TARGET")

    def test_duplicate_prediction_ids_fail_closed(self):
        out = audit_prediction_outcomes(candles([(100,101,99,100)]*3),
                                        [prediction(), prediction()])
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_invalid_barriers_fail_closed(self):
        out = audit_prediction_outcomes(candles([(100,101,99,100)]*3),
                                        [prediction(stop=105)])
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_extreme_prediction_price_fails_closed(self):
        out = audit_prediction_outcomes(
            candles([(100,101,99,100)]*3),
            [prediction(entry=10**1000)])
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_invalid_candle_history_fails_closed(self):
        rows = candles([(100,101,99,100)]*3)
        rows[-1] = Candle(rows[-2].time, 100,101,99,100)
        out = audit_prediction_outcomes(rows, [prediction()])
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_no_future_bar_is_used_at_issue_timestamp(self):
        rows = [(100,101,99,100), (100,105,99,104), (104,105,103,104)]
        out = audit_prediction_outcomes(candles(rows), [prediction()])
        self.assertEqual(out["outcomes"][0]["bars_observed"], 2)
        self.assertNotEqual(out["outcomes"][0]["resolved_at"], candles(rows)[0].time)

    def test_auditor_never_marks_predictions_actionable(self):
        out = audit_prediction_outcomes(
            candles([(100,101,99,100)]*3), [prediction()])
        self.assertTrue(out["research_only"])
        self.assertFalse(out["actionable"])


if __name__ == "__main__":
    unittest.main()
