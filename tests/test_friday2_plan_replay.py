import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from friday2_core import Candle
from friday2_plan_replay import PLAN_ANALYZERS, closed_slice, run_plan_candidate_replay


class CausalSliceTests(unittest.TestCase):
    def test_candle_prefix_is_zero_copy_read_only_and_list_compatible(self):
        from friday2_plan_replay import _CandlePrefix

        rows = [
            Candle(f"2026-01-01T00:{minute:02d}:00+00:00", 100, 101, 99, 100)
            for minute in (0, 5, 10, 15)
        ]
        view = _CandlePrefix(rows, 3)
        self.assertIsInstance(view, list)
        self.assertIs(view._rows, rows)
        self.assertEqual(len(view), 3)
        self.assertIs(view[0], rows[0])
        self.assertIs(view[-1], rows[2])
        self.assertEqual(view[1:], rows[1:3])
        self.assertEqual(list(reversed(view)), list(reversed(rows[:3])))
        with self.assertRaisesRegex(TypeError, "read-only"):
            view.append(rows[3])

    def test_excludes_still_forming_and_future_candles(self):
        rows = [
            Candle("2026-01-01T00:00:00+00:00", 100, 101, 99, 100),
            Candle("2026-01-01T00:05:00+00:00", 100, 101, 99, 100),
            Candle("2026-01-01T00:10:00+00:00", 100, 101, 99, 100),
        ]
        decision = datetime(2026, 1, 1, 0, 10, tzinfo=timezone.utc)
        self.assertEqual(
            [row.time for row in closed_slice(rows, 5, decision)],
            ["2026-01-01T00:00:00+00:00", "2026-01-01T00:05:00+00:00"],
        )

    def test_rejects_naive_decision_time(self):
        with self.assertRaises(ValueError):
            closed_slice([], 5, datetime(2026, 1, 1))

    def test_rejects_duplicate_or_out_of_order_input(self):
        row = Candle("2026-01-01T00:00:00+00:00", 100, 101, 99, 100)
        with self.assertRaises(ValueError):
            closed_slice([row, row], 5,
                         datetime(2026, 1, 1, 1, tzinfo=timezone.utc))


class PlanReplayTests(unittest.TestCase):
    def test_all_plans_receive_only_closed_timeframe_slices(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def rows(minutes, count):
            return [
                Candle((start + timedelta(minutes=minutes * i)).isoformat(),
                       100, 101, 99, 100)
                for i in range(count)
            ]

        data = {"M5": rows(5, 3), "M15": rows(15, 2), "H1": rows(60, 2)}
        observed = {"A": [], "B": [], "C": []}

        def analyzer(plan):
            def run(sliced, now, **kwargs):
                observed[plan].append((now, {
                    tf: [datetime.fromisoformat(c.time) + timedelta(
                        minutes={"M5": 5, "M15": 15, "H1": 60}[tf]
                    ) for c in candles]
                    for tf, candles in sliced.items()
                }))
                return {"status": "WAIT", "plan": plan, "reason": "fixture"}
            return run

        with patch("friday2_plan_replay.PLAN_ANALYZERS", {
            "A": analyzer("A"), "B": analyzer("B"), "C": analyzer("C")
        }):
            report = run_plan_candidate_replay(data)

        self.assertEqual(set(report["ledgers"]), {"A", "B", "C"})
        self.assertFalse(report["performance_evaluated"])
        self.assertFalse(report["live_trading_approved"])
        self.assertEqual([report["summaries"][p]["decision_count"] for p in "ABC"], [3, 3, 3])
        self.assertGreaterEqual(report["replay_elapsed_seconds"], 0)
        for plan in "ABC":
            self.assertGreaterEqual(report["summaries"][plan]["analyzer_elapsed_seconds"], 0)
            self.assertGreaterEqual(
                report["summaries"][plan]["average_analyzer_ms_per_decision"], 0
            )
        for plan in "ABC":
            for decision, close_times in observed[plan]:
                for closes in close_times.values():
                    self.assertTrue(all(close <= decision for close in closes))

    def test_precomputed_mtf_ema_preserves_each_plan_result(self):
        from friday2_core import ema_prefix_series, swing_points
        from friday2_plans import _REPLAY_VALIDATION_TOKEN

        start = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def rows(minutes, count, base):
            result = []
            for i in range(count):
                close = base + ((i * 7) % 19) * 0.13 + i * 0.015
                stamp = start + timedelta(minutes=minutes * i)
                result.append(Candle(stamp.isoformat(), close - 0.1,
                                     close + 0.4, close - 0.5, close))
            return result

        data = {
            "M5": rows(5, 180, 2000.0),
            "M15": rows(15, 80, 2000.0),
            "H1": rows(60, 80, 2000.0),
        }
        now = datetime(2026, 1, 5, tzinfo=timezone.utc)
        ema_context = {}
        for timeframe in ("M15", "H1"):
            series = ema_prefix_series(
                [c.close for c in data[timeframe]], 20
            )
            ema_context[timeframe] = (series[-1], series[-2])

        for plan, analyzer in PLAN_ANALYZERS.items():
            kwargs = {"_validation_token": _REPLAY_VALIDATION_TOKEN}
            if plan == "B":
                kwargs["_precomputed_swings"] = swing_points(data["M5"])
            expected = analyzer(data, now, **kwargs)
            actual = analyzer(
                data, now, **kwargs, _precomputed_ema=ema_context
            )
            self.assertEqual(actual, expected, f"Plan {plan}")

    def test_replay_precomputes_plan_b_swings_once_for_all_decisions(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def rows(minutes, count):
            return [
                Candle((start + timedelta(minutes=minutes * i)).isoformat(),
                       100 + i * 0.01, 101 + i * 0.01, 99 + i * 0.01, 100 + i * 0.01)
                for i in range(count)
            ]

        data = {"M5": rows(5, 40), "M15": rows(15, 40), "H1": rows(60, 40)}
        import friday2_plan_replay
        original = friday2_plan_replay.swing_points
        with patch("friday2_plan_replay.swing_points", wraps=original) as counted:
            report = run_plan_candidate_replay(data)
        self.assertEqual(counted.call_count, 1)
        self.assertEqual(report["summaries"]["B"]["decision_count"], 40)

    def test_real_plan_analyzers_are_invoked_without_signature_mismatch(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def rows(minutes, count):
            return [
                Candle((start + timedelta(minutes=minutes * i)).isoformat(),
                       100 + i * 0.01, 101 + i * 0.01, 99 + i * 0.01, 100 + i * 0.01)
                for i in range(count)
            ]

        data = {"M5": rows(5, 30), "M15": rows(15, 30), "H1": rows(60, 30)}
        report = run_plan_candidate_replay(data)
        self.assertEqual(set(report["summaries"]), {"A", "B", "C"})
        self.assertTrue(all(report["summaries"][p]["decision_count"] == 30 for p in "ABC"))
        self.assertFalse(report["performance_evaluated"])

    def test_bounded_replay_invokes_analyzers_only_inside_decision_window(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def rows(minutes, count):
            return [
                Candle((start + timedelta(minutes=minutes * i)).isoformat(),
                       100, 101, 99, 100)
                for i in range(count)
            ]

        data = {"M5": rows(5, 20), "M15": rows(15, 20), "H1": rows(60, 20)}
        observed = {plan: [] for plan in "ABC"}

        def analyzer(plan):
            def run(sliced, now, **kwargs):
                observed[plan].append(now)
                return {"status": "WAIT", "reason": "bounded fixture"}
            return run

        window_start = start + timedelta(minutes=30)
        window_end = start + timedelta(minutes=45)
        with patch("friday2_plan_replay.PLAN_ANALYZERS", {
            plan: analyzer(plan) for plan in "ABC"
        }):
            report = run_plan_candidate_replay(
                data, start=window_start, end=window_end
            )

        expected = [
            start + timedelta(minutes=30),
            start + timedelta(minutes=35),
            start + timedelta(minutes=40),
        ]
        for plan in "ABC":
            self.assertEqual(observed[plan], expected)
            self.assertEqual(report["summaries"][plan]["decision_count"], 3)

    def test_end_boundary_is_exclusive(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {
            "M5": [
                Candle((start + timedelta(minutes=5 * i)).isoformat(),
                       100, 101, 99, 100)
                for i in range(3)
            ],
            "M15": [],
            "H1": [],
        }
        with patch("friday2_plan_replay.PLAN_ANALYZERS", {
            plan: (lambda sliced, now, **kwargs: {"status": "WAIT", "reason": "fixture"})
            for plan in "ABC"
        }):
            report = run_plan_candidate_replay(
                data, start=start, end=start + timedelta(minutes=10)
            )
        for plan in "ABC":
            self.assertEqual(report["summaries"][plan]["decision_count"], 1)
            self.assertEqual(
                report["ledgers"][plan][0]["decision_time"],
                (start + timedelta(minutes=5)).isoformat(),
            )

    def test_replay_rejects_invalid_ohlc_during_single_archive_validation(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        bad = Candle(start.isoformat(), 100, 99, 98, 100)
        good = Candle((start + timedelta(minutes=5)).isoformat(), 100, 101, 99, 100)
        with self.assertRaisesRegex(ValueError, "inconsistent OHLC"):
            run_plan_candidate_replay({
                "M5": [good, bad],
                "M15": [good, Candle((start + timedelta(minutes=15)).isoformat(), 100, 101, 99, 100)],
                "H1": [good, Candle((start + timedelta(hours=1)).isoformat(), 100, 101, 99, 100)],
            })

    def test_replay_validation_fast_path_skips_revalidating_each_prefix(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)

        def rows(minutes, count):
            return [
                Candle((start + timedelta(minutes=minutes * i)).isoformat(),
                       100, 101, 99, 100)
                for i in range(count)
            ]

        data = {"M5": rows(5, 30), "M15": rows(15, 30), "H1": rows(60, 30)}
        with patch("friday2_plans._valid_candles", wraps=__import__(
                "friday2_plans")._valid_candles) as validator:
            report = run_plan_candidate_replay(data)
        self.assertEqual(validator.call_count, 0)
        self.assertEqual(report["summaries"]["A"]["decision_count"], 30)

    def test_no_candidate_plan_is_not_evaluated_not_zero_loss(self):
        data = {"M5": [], "M15": [], "H1": []}
        report = run_plan_candidate_replay(data)
        for plan in "ABC":
            self.assertEqual(report["summaries"][plan]["status"], "NOT_EVALUATED")
            self.assertEqual(report["summaries"][plan]["candidate_count"], 0)


if __name__ == "__main__":
    unittest.main()
