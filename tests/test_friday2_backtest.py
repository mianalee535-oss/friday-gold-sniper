"""Tests for leakage-aware historical walk-forward evaluation."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import friday2_backtest as backtest
from friday2_core import Candle


def series(start, count, minutes):
    return [
        Candle((start + timedelta(minutes=i * minutes)).isoformat(),
               2000.0, 2002.0, 1998.0, 2001.0)
        for i in range(count)
    ]


class WalkForwardTests(unittest.TestCase):
    def test_rejects_invalid_lookahead_and_warmup(self):
        data = {"M5": [], "M15": [], "H1": []}
        with self.assertRaises(ValueError):
            backtest.walk_forward_backtest(data, lookahead_m5=0)
        with self.assertRaises(ValueError):
            backtest.walk_forward_backtest(data, warmup_m5=20)

    def test_cost_model_deducts_round_trip_cost_from_r(self):
        outcome = backtest._apply_cost_model(
            {"status": "TP2", "realized_r": 1.75}, risk_points=10, cost_points=1
        )
        self.assertEqual(outcome["gross_realized_r"], 1.75)
        self.assertEqual(outcome["cost_r"], 0.1)
        self.assertEqual(outcome["realized_r"], 1.65)

    def test_cost_model_rejects_invalid_costs(self):
        for cost in (-0.1, float("nan"), float("inf"), True):
            with self.subTest(cost=cost):
                with self.assertRaises(ValueError):
                    backtest._apply_cost_model(
                        {"status": "TP2", "realized_r": 1.75}, 10, cost
                    )

    def test_cost_model_rejects_invalid_risk_distance(self):
        for risk in (0, -1, float("nan"), float("inf"), True):
            with self.subTest(risk=risk):
                with self.assertRaises(ValueError):
                    backtest._apply_cost_model(
                        {"status": "STOP", "realized_r": -1.0},
                        risk_points=risk, cost_points=0.1,
                    )

    def test_cost_model_rejects_nonfinite_or_boolean_realized_r(self):
        for realized in (float("nan"), float("inf"), True, "bad"):
            with self.subTest(realized=realized):
                with self.assertRaises(ValueError):
                    backtest._apply_cost_model(
                        {"status": "TP2", "realized_r": realized},
                        risk_points=10, cost_points=0.1,
                    )

    def test_cost_model_does_not_charge_open_trade_before_exit(self):
        original = {"status": "OPEN", "realized_r": 0.75,
                    "tp1_taken": True, "remaining_fraction": 0.5}
        result = backtest._apply_cost_model(
            original, risk_points=10, cost_points=0.5
        )
        self.assertEqual(result, original)

    def test_cost_model_preserves_zero_cost_result(self):
        original = {"status": "TP2", "realized_r": 1.75}
        result = backtest._apply_cost_model(original, risk_points=10, cost_points=0)
        self.assertEqual(result["realized_r"], 1.75)
        self.assertEqual(result["cost_r"], 0.0)
        self.assertEqual(original, {"status": "TP2", "realized_r": 1.75})

    def test_dataset_rejects_nonpositive_and_nonfinite_prices(self):
        base = {"datetime": "2026-01-01T00:00:00Z", "open": 2000,
                "high": 2002, "low": 1998, "close": 2001}
        for field, value in (("open", 0), ("low", -1), ("close", float("inf"))):
            raw = {tf: [dict(base)] for tf in ("M5", "M15", "H1")}
            raw["M5"][0][field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaisesRegex(ValueError, "invalid OHLC"):
                    backtest._parse_dataset(raw)

    def test_requires_all_three_timeframes(self):
        with self.assertRaises(ValueError):
            backtest.walk_forward_backtest({"M5": [], "M15": []})

    def test_walk_forward_rejects_unordered_candles(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {
            "M5": list(reversed(series(start, 24, 5))),
            "M15": series(start - timedelta(hours=7), 40, 15),
            "H1": series(start - timedelta(hours=22), 30, 60),
        }
        with self.assertRaisesRegex(ValueError, "M5 candles must be strictly chronological"):
            backtest.walk_forward_backtest(data, warmup_m5=21, lookahead_m5=2)

    def test_dataset_rejects_naive_timestamps(self):
        raw = {tf: [{"datetime": "2026-01-01T00:00:00",
                     "open": "2000", "high": "2001",
                     "low": "1999", "close": "2000"}]
               for tf in ("M5", "M15", "H1")}
        with self.assertRaises(ValueError):
            backtest._parse_dataset(raw)

    def test_dataset_rejects_boolean_ohlc_prices(self):
        for key in ("open", "high", "low", "close"):
            row = {"datetime": "2026-01-01T00:00:00Z",
                   "open": "2000", "high": "2001",
                   "low": "1999", "close": "2000"}
            row[key] = True
            raw = {tf: [row] for tf in ("M5", "M15", "H1")}
            with self.subTest(field=key):
                with self.assertRaisesRegex(ValueError, "boolean OHLC"):
                    backtest._parse_dataset(raw)

    def test_dataset_rejects_duplicate_timestamps(self):
        row = {"datetime": "2026-01-01T00:00:00Z",
               "open": "2000", "high": "2001",
               "low": "1999", "close": "2000"}
        raw = {tf: [row, row] for tf in ("M5", "M15", "H1")}
        with self.assertRaisesRegex(ValueError, "duplicate"):
            backtest._parse_dataset(raw)

    def test_higher_timeframe_data_is_closed_before_decision(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {
            "M5": series(start, 24, 5),
            "M15": series(start - timedelta(hours=7), 40, 15),
            "H1": series(start - timedelta(hours=22), 30, 60),
        }
        seen = []

        def fake_analyze(history, now, **kwargs):
            seen.append((now, history))
            if len(seen) == 1:
                return {"status": "CANDIDATE", "signal": {
                    "direction": "BUY", "entry": 2000, "stop": 1990,
                    "target1": 2015, "target2": 2020},
                    "trigger": {"kind": "SELL_SIDE_SWEEP", "level": 1998}}
            return {"status": "WAIT"}

        with patch.object(backtest, "analyze_xauusd_setup", side_effect=fake_analyze):
            with patch.object(backtest, "evaluate_trade_path",
                              return_value={"status": "TP2", "realized_r": 1.75}):
                report = backtest.walk_forward_backtest(
                    data, warmup_m5=21, lookahead_m5=2
                )

        self.assertEqual(report["candidate_count"], 1)
        self.assertEqual(report["closed_trades"], 1)
        self.assertEqual(report["strategy_assessment"],
                         "POSITIVE_NET_EXPECTANCY_AFTER_ASSUMED_COSTS")
        self.assertFalse(report["live_trading_approved"])
        self.assertEqual(report["performance_by_trigger"]["SELL_SIDE_SWEEP"]["closed_trades"], 1)
        self.assertEqual(report["performance_by_utc_hour"]["1"]["closed_trades"], 1)
        self.assertEqual(report["performance_by_month"]["2026-01"]["closed_trades"], 1)
        self.assertEqual(report["performance_by_month"]["2026-01"]["sample_size_assessment"], "VERY_SMALL")
        self.assertEqual(report["performance_by_weekday_utc"]["Thursday"]["closed_trades"], 1)
        self.assertEqual(report["performance_by_weekday_utc"]["Thursday"]["sample_size_assessment"], "VERY_SMALL")
        self.assertEqual(report["sample_size_assessment"], "VERY_SMALL")
        self.assertEqual(report["results"][0]["trigger_level"], 1998)
        self.assertEqual([x["round_trip_cost_points"] for x in report["cost_sensitivity"]],
                         [0.0, 0.05, 0.10, 0.20, 0.30, 0.50])
        self.assertEqual(report["cost_sensitivity"][0]["expectancy_r"], 1.75)
        self.assertLess(report["cost_sensitivity"][-1]["expectancy_r"], 1.75)
        decision_time, history = seen[0]
        self.assertTrue(all(
            backtest._stamp(c.time) + timedelta(minutes=15) <= decision_time
            for c in history["M15"]
        ))
        self.assertTrue(all(
            backtest._stamp(c.time) + timedelta(minutes=60) <= decision_time
            for c in history["H1"]
        ))


    def test_quarterly_holdouts_are_chronological_and_exclude_future_data(self):
        starts = [
            datetime(2026, 1, 1, tzinfo=timezone.utc),
            datetime(2026, 4, 1, tzinfo=timezone.utc),
            datetime(2026, 7, 1, tzinfo=timezone.utc),
            datetime(2026, 10, 1, tzinfo=timezone.utc),
        ]
        m5, m15, h1 = [], [], []
        for start in starts:
            m5.extend(series(start, 24, 5))
            m15.extend(series(start - timedelta(hours=8), 24, 15))
            h1.extend(series(start - timedelta(days=2), 24, 60))
        data = {"M5": m5, "M15": m15, "H1": h1}
        captured = []

        def fake_backtest(fold_data, **kwargs):
            captured.append((fold_data, kwargs))
            return {
                "candidate_count": 0, "tested_trades": 0, "closed_trades": 0,
                "open_or_unresolved": 0, "win_rate_pct": None,
                "expectancy_r": None, "total_r": 0, "max_drawdown_r": 0,
                "sample_size_assessment": "VERY_SMALL",
                "strategy_assessment": "NO_EVIDENCE", "cost_sensitivity": [],
                "results": [],
            }

        with patch.object(backtest, "walk_forward_backtest", side_effect=fake_backtest):
            report = backtest.quarterly_walk_forward_backtest(
                data, year=2026, warmup_m5=21, lookahead_m5=4
            )
        self.assertEqual([x["fold"] for x in report["folds"]], ["Q1", "Q2", "Q3", "Q4"])
        self.assertFalse(report["live_trading_approved"])
        self.assertEqual(len(captured), 4)
        for index, (fold, captured_item) in enumerate(zip(report["folds"], captured)):
            fold_data, kwargs = captured_item
            start = datetime.fromisoformat(fold["window_start_utc"])
            end = datetime.fromisoformat(fold["window_end_exclusive_utc"])
            self.assertEqual(kwargs["decision_start_time"], start)
            self.assertEqual(kwargs["decision_end_time"], end)
            self.assertGreaterEqual(fold["m5_warmup_bars_before_window"], 0)
            if index < 3:
                self.assertTrue(any(backtest._stamp(c.time) >= end for c in fold_data["M5"]))
            if index > 0:
                self.assertTrue(any(backtest._stamp(c.time) < start for c in fold_data["M5"]))

    def test_quarterly_holdout_rejects_out_of_window_signal(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {
            "M5": series(start, 24, 5),
            "M15": series(start - timedelta(hours=8), 24, 15),
            "H1": series(start - timedelta(days=2), 24, 60),
        }

        def fake_backtest(fold_data, **kwargs):
            return {"results": [{"signal_time": "2025-12-31T23:55:00+00:00"}]}

        with patch.object(backtest, "walk_forward_backtest", side_effect=fake_backtest):
            with self.assertRaisesRegex(ValueError, "outside its evaluation window"):
                backtest.quarterly_walk_forward_backtest(
                    data, year=2026, warmup_m5=21, lookahead_m5=4
                )

    def test_quarterly_holdout_rejects_invalid_year(self):
        data = {"M5": [], "M15": [], "H1": []}
        for year in (True, 1969, 9999):
            with self.subTest(year=year):
                with self.assertRaises(ValueError):
                    backtest.quarterly_walk_forward_backtest(data, year=year)


    def test_decision_window_excludes_late_signals_but_exit_uses_post_window_bars(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {
            "M5": series(start, 32, 5),
            "M15": series(start - timedelta(hours=8), 40, 15),
            "H1": series(start - timedelta(hours=22), 30, 60),
        }
        seen = []
        future_seen = []

        def fake_analyze(history, now, **kwargs):
            seen.append((now, history))
            if len(seen) == 1:
                return {"status": "CANDIDATE", "signal": {
                    "direction": "BUY", "entry": 2000, "stop": 1990,
                    "target1": 2015, "target2": 2020}}
            return {"status": "WAIT"}

        def fake_exit(direction, entry, stop, target1, target2, future):
            future_seen.extend(future)
            return {"status": "TP2", "realized_r": 1.75}

        with patch.object(backtest, "analyze_xauusd_setup", side_effect=fake_analyze):
            with patch.object(backtest, "evaluate_trade_path", side_effect=fake_exit):
                report = backtest.walk_forward_backtest(
                    data, warmup_m5=21, lookahead_m5=8,
                    decision_start_time=start + timedelta(minutes=105),
                    decision_end_time=start + timedelta(minutes=120),
                )

        self.assertEqual(report["candidate_count"], 1)
        self.assertEqual(len(seen), 3)
        self.assertTrue(all(backtest._stamp(c.time) < start + timedelta(minutes=120)
                            for _, history in seen for c in history["M5"]))
        self.assertTrue(future_seen)
        self.assertTrue(all(backtest._stamp(c.time) >= seen[0][0] for c in future_seen))
        self.assertTrue(any(backtest._stamp(c.time) >= start + timedelta(minutes=120)
                            for c in future_seen))

    def test_decision_window_requires_ordered_timezone_aware_bounds(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        data = {
            "M5": series(start, 24, 5),
            "M15": series(start - timedelta(hours=7), 40, 15),
            "H1": series(start - timedelta(hours=22), 30, 60),
        }
        with self.assertRaisesRegex(ValueError, "decision_start_time must be timezone-aware"):
            backtest.walk_forward_backtest(
                data, decision_start_time=datetime(2026, 1, 1)
            )
        with self.assertRaisesRegex(ValueError, "must be before"):
            backtest.walk_forward_backtest(
                data, decision_start_time=start,
                decision_end_time=start,
            )


if __name__ == "__main__":
    unittest.main()
