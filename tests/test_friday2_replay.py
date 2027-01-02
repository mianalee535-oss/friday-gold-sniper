"""Tests for as-of closed-candle slicing and coverage diagnostics."""
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_replay import audit_candle_coverage, closed_candles_as_of


def candles(start, count, minutes):
    return [
        Candle((start + timedelta(minutes=i * minutes)).isoformat(),
               2000.0, 2002.0, 1998.0, 2001.0)
        for i in range(count)
    ]


class AsOfReplayTests(unittest.TestCase):
    def test_exact_close_boundary_is_admitted(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 3, 15)
        decision = start + timedelta(minutes=30)
        self.assertEqual(closed_candles_as_of(data, "M15", decision), data[:2])

    def test_one_second_before_close_excludes_candle(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 3, 15)
        decision = start + timedelta(minutes=29, seconds=59)
        self.assertEqual(closed_candles_as_of(data, "M15", decision), data[:1])

    def test_higher_timeframe_candle_not_admitted_before_close(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 2, 60)
        decision = start + timedelta(minutes=60)
        self.assertEqual(closed_candles_as_of(data, "H1", decision), data[:1])

    def test_future_data_mutation_does_not_change_as_of_history(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 5, 5)
        decision = start + timedelta(minutes=15)
        before = closed_candles_as_of(data, "M5", decision)
        data[-1] = Candle(data[-1].time, 2100, 2200, 2000, 2150)
        after = closed_candles_as_of(data, "M5", decision)
        self.assertEqual(before, after)

    def test_rejects_naive_decision_time(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            closed_candles_as_of(candles(start, 2, 5), "M5",
                                 datetime(2026, 1, 1, 0, 10))

    def test_rejects_unordered_or_duplicate_candles(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 3, 5)
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            closed_candles_as_of([data[1], data[0]], "M5",
                                 start + timedelta(hours=1))
        with self.assertRaisesRegex(ValueError, "strictly chronological"):
            audit_candle_coverage({"M5": [data[0], data[0]]})

    def test_coverage_reports_gap_without_calling_it_a_market_closure(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 2, 5) + candles(start + timedelta(minutes=20), 1, 5)
        report = audit_candle_coverage({"M5": data})["M5"]
        self.assertEqual(report["gap_count"], 1)
        self.assertEqual(report["gaps"][0]["missing_interval_slots"], 2)
        self.assertIn("NOT_ASSESSED", report["session_interpretation"])

    def test_coverage_marks_irregular_gap(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = candles(start, 2, 5)
        data.append(Candle((start + timedelta(minutes=13)).isoformat(),
                           2000, 2002, 1998, 2001))
        report = audit_candle_coverage({"M5": data})["M5"]
        self.assertEqual(report["irregular_gap_count"], 1)
        self.assertIsNone(report["gaps"][0]["missing_interval_slots"])


    def test_timeline_calls_evaluator_once_per_m5_close_with_asof_slices(self):
        from friday2_replay import replay_decision_timeline
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        m5 = candles(start, 4, 5)
        m15 = candles(start, 2, 15)
        seen = []
        def evaluator(decision_time, data):
            seen.append((decision_time, len(data["M5"]), len(data["M15"])))
            return {"status": "WAIT"}
        out = replay_decision_timeline({"M5": m5, "M15": m15}, evaluator)
        self.assertEqual(len(out), 4)
        self.assertEqual([x[1] for x in seen], [1, 2, 3, 4])
        self.assertEqual([x[2] for x in seen], [0, 0, 1, 1])

    def test_timeline_never_exposes_future_candles_to_evaluator(self):
        from friday2_replay import replay_decision_timeline
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        m5 = candles(start, 5, 5)
        observed = []
        def evaluator(decision_time, data):
            observed.append(all(
                datetime.fromisoformat(c.time) + timedelta(minutes=5) <= decision_time
                for c in data["M5"]
            ))
            return {"status": "WAIT"}
        replay_decision_timeline({"M5": m5}, evaluator)
        self.assertTrue(all(observed))

    def test_timeline_filters_decision_time_bounds(self):
        from friday2_replay import replay_decision_timeline
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        m5 = candles(start, 5, 5)
        out = replay_decision_timeline(
            {"M5": m5}, lambda _now, _data: {"status": "WAIT"},
            start_time=start + timedelta(minutes=10),
            end_time=start + timedelta(minutes=20),
        )
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0]["decision_time"], (start + timedelta(minutes=10)).isoformat())

    def test_timeline_rejects_non_dict_evaluator_output(self):
        from friday2_replay import replay_decision_timeline
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, "return a dict"):
            replay_decision_timeline({"M5": candles(start, 1, 5)},
                                     lambda _now, _data: None)


    def test_timeline_validates_each_timeframe_once_for_all_decisions(self):
        import friday2_replay as replay
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {"M5": candles(start, 10, 5), "M15": candles(start, 4, 15)}
        with patch.object(replay, "_validated_times", wraps=replay._validated_times) as validator:
            out = replay.replay_decision_timeline(
                data, lambda _now, _data: {"status": "WAIT"}
            )
        self.assertEqual(len(out), 10)
        self.assertEqual(validator.call_count, 2)


    def test_timeline_caps_asof_history_to_live_fetch_limits(self):
        from friday2_replay import replay_decision_timeline
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {"M5": candles(start, 10, 5), "M15": candles(start, 6, 15)}
        seen = []
        out = replay_decision_timeline(
            data,
            lambda _now, rows: seen.append(
                (len(rows["M5"]), len(rows["M15"]))
            ) or {"status": "WAIT"},
            max_history={"M5": 3, "M15": 2},
        )
        self.assertEqual(len(out), 10)
        self.assertEqual(seen[-1], (3, 2))

    def test_timeline_rejects_invalid_history_limits(self):
        from friday2_replay import replay_decision_timeline
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {"M5": candles(start, 2, 5)}
        for limits in ({"M5": 0}, {"M5": True}, {}, {"M5": 2, "H1": 3}):
            with self.subTest(limits=limits):
                with self.assertRaisesRegex(ValueError, "max_history"):
                    replay_decision_timeline(
                        data, lambda _now, _rows: {"status": "WAIT"},
                        max_history=limits,
                    )


if __name__ == "__main__":
    unittest.main()
