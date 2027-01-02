"""Tests for leakage-aware multi-framework prediction validation."""
import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_framework_intelligence import aggregate_framework_evidence
from friday2_framework_validation import validate_framework_alignment


def candles(rows):
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    return [Candle((start + timedelta(minutes=5 * i)).isoformat(), *row)
            for i, row in enumerate(rows)]


def snapshot(time, direction="BULLISH"):
    observations = [
        {"framework": "AUCTION", "observation_id": "a-" + time,
         "observed_at": time, "direction": direction, "classification": "TEST",
         "source_id": "profile", "provenance": "VERIFIED_PROFILE", "timeframe": "M15"},
        {"framework": "STRUCTURE", "observation_id": "s-" + time,
         "observed_at": time, "direction": direction, "classification": "TEST",
         "source_id": "ohlc", "provenance": "CLOSED_OHLC", "timeframe": "M5"},
    ]
    return aggregate_framework_evidence(observations, time)


class FrameworkValidationTests(unittest.TestCase):
    def test_aligned_prediction_is_scored_only_against_later_candles(self):
        rows = [(100, 101, 99, 100)] * 16 + [(100 + i, 102 + i, 99 + i, 101 + i)
                                             for i in range(1, 13)]
        data = candles(rows)
        snap = snapshot(data[15].time)
        result = validate_framework_alignment(data, [snap], horizon=5)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["samples"][0]["decision_time"], data[15].time)
        self.assertEqual(result["samples"][0]["label_start_time"], data[16].time)
        self.assertEqual(result["samples"][0]["outcome"], "DIRECTION_MATCH")
        self.assertFalse(result["trade_metrics_available"])

    def test_conflicted_or_single_framework_state_is_not_multi_framework_prediction(self):
        data = candles([(100, 101, 99, 100)] * 20 + [(100, 101, 99, 100)] * 5)
        one = aggregate_framework_evidence([
            {"framework": "AUCTION", "observation_id": "a1",
             "observed_at": data[15].time, "direction": "BULLISH",
             "classification": "TEST", "source_id": "p", "provenance": "P1",
             "timeframe": "M15"}], data[15].time)
        result = validate_framework_alignment(data, [one], horizon=3)
        self.assertEqual(result["samples"][0]["predicted_direction"], "UNRESOLVED")
        self.assertEqual(result["summary"]["single_framework_count"], 1)

    def test_conflicting_future_direction_is_counted_as_missed_move(self):
        rows = [(100, 101, 99, 100)] * 16 + [(100 - i, 101 - i, 98 - i, 99 - i)
                                             for i in range(1, 13)]
        data = candles(rows)
        snap = snapshot(data[15].time, "BULLISH")
        result = validate_framework_alignment(data, [snap], horizon=5)
        self.assertEqual(result["samples"][0]["outcome"], "DIRECTION_MISMATCH")
        self.assertEqual(result["summary"]["direction_mismatch_count"], 1)

    def test_future_mutation_cannot_change_recomputed_framework_snapshot(self):
        data = candles([(100, 101, 99, 100)] * 16 + [(100 + i, 102 + i, 99 + i, 101 + i)
                                                     for i in range(1, 8)])
        snap = snapshot(data[15].time)
        changed = list(data)
        for i in range(16, len(changed)):
            candle = changed[i]
            changed[i] = Candle(candle.time, candle.open, candle.high + 30,
                                candle.low - 30, candle.close - 20)
        a = validate_framework_alignment(data, [snap], horizon=5)
        b = validate_framework_alignment(changed, [snap], horizon=5)
        self.assertEqual(a["samples"][0]["alignment"], b["samples"][0]["alignment"])
        self.assertEqual(a["samples"][0]["predicted_direction"], b["samples"][0]["predicted_direction"])

    def test_incomplete_horizon_is_not_scored(self):
        data = candles([(100, 101, 99, 100)] * 18)
        snap = snapshot(data[16].time)
        result = validate_framework_alignment(data, [snap], horizon=5)
        self.assertEqual(result["samples"][0]["outcome"], "INCOMPLETE")
        self.assertEqual(result["summary"]["incomplete_count"], 1)

    def test_duplicate_or_non_causal_snapshots_fail_closed(self):
        data = candles([(100, 101, 99, 100)] * 24)
        first = snapshot(data[15].time)
        self.assertEqual(validate_framework_alignment(data, [first, first])["status"], "UNAVAILABLE")
        future = snapshot("2027-01-02T00:00:00Z")
        self.assertEqual(validate_framework_alignment(data, [future])["status"], "UNAVAILABLE")

    def test_gap_and_invalid_parameters_fail_closed(self):
        data = candles([(100, 101, 99, 100)] * 24)
        snap = snapshot(data[15].time)
        self.assertEqual(validate_framework_alignment(data, [snap], max_gap_seconds=60)["status"],
                         "UNAVAILABLE")
        with self.assertRaises(ValueError):
            validate_framework_alignment(data, [snap], label_atr_threshold=0)
        with self.assertRaises(ValueError):
            validate_framework_alignment(data, [snap], min_efficiency=2)


if __name__ == "__main__":
    unittest.main()
