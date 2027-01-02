import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from friday2_core import Candle
from friday2_plan_replay import run_plan_performance_replay


START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_rows(interval, count, high=2005.0, low=1995.0):
    return [
        Candle((START + timedelta(minutes=interval * i)).isoformat(),
               2000.0, high, low, 2000.0)
        for i in range(count)
    ]


def candidate_analyzer(plan):
    def analyze(sliced, decision, **kwargs):
        signal_time = (decision - timedelta(minutes=5)).isoformat()
        if decision != START + timedelta(minutes=5):
            return {"status": "WAIT", "plan": plan, "reason": "fixture"}
        signal = {
            "symbol": "XAUUSD", "timeframe": "M5", "direction": "BUY",
            "entry": 2000.0, "stop": 1990.0, "target1": 2015.0,
            "target2": 2020.0, "candle_time": signal_time,
        }
        return {"status": "CANDIDATE", "plan": plan, "signal": signal,
                "signal_id": f"{plan}-fixture"}
    return analyze


class PlanPerformanceReplayTests(unittest.TestCase):
    def test_each_plan_gets_independent_closed_ohlc_exit_result(self):
        data = {
            "M5": [
                Candle(START.isoformat(), 2000, 2005, 1995, 2000),
                Candle((START + timedelta(minutes=5)).isoformat(),
                       2000, 2021, 1995, 2018),
                Candle((START + timedelta(minutes=10)).isoformat(),
                       2018, 2022, 2015, 2020),
            ],
            "M15": make_rows(15, 2),
            "H1": make_rows(60, 2),
        }
        analyzers = {plan: candidate_analyzer(plan) for plan in "ABC"}
        provenance = {"provenance": {
            tf: {"source_id": f"fixture-{tf}", "price_side": "BID"}
            for tf in ("M5", "M15", "H1")
        }}
        with patch("friday2_plan_replay.PLAN_ANALYZERS", analyzers):
            report = run_plan_performance_replay(data, provenance=provenance)

        self.assertFalse(report["live_trading_approved"])
        self.assertFalse(report["portfolio_performance_evaluated"])
        for plan in "ABC":
            self.assertEqual(report["summaries"][plan]["candidate_count"], 1)
            self.assertEqual(report["summaries"][plan]["closed_trade_count"], 1)
            self.assertEqual(report["summaries"][plan]["total_realized_r"], 1.75)
            self.assertEqual(report["trades"][plan][0]["exit"]["status"], "TP2")
            self.assertEqual(
                report["trades"][plan][0]["source_provenance"]["M5"]["source_id"],
                "fixture-M5",
            )

    def test_exit_bar_closing_exactly_at_exclusive_end_is_not_used(self):
        data = {
            "M5": [
                Candle(START.isoformat(), 2000, 2005, 1995, 2000),
                Candle((START + timedelta(minutes=5)).isoformat(),
                       2000, 2021, 1995, 2018),
                Candle((START + timedelta(minutes=10)).isoformat(),
                       2018, 2022, 2015, 2020),
            ],
            "M15": make_rows(15, 2),
            "H1": make_rows(60, 2),
        }
        end = START + timedelta(minutes=10)
        with patch("friday2_plan_replay.PLAN_ANALYZERS", {
            plan: candidate_analyzer(plan) for plan in "ABC"
        }):
            report = run_plan_performance_replay(data, end=end)

        for plan in "ABC":
            self.assertEqual(report["summaries"][plan]["closed_trade_count"], 0)
            self.assertEqual(report["summaries"][plan]["open_horizon_count"], 1)

    def test_missing_future_m5_bar_is_unavailable_not_a_closed_trade(self):
        data = {
            "M5": [
                Candle(START.isoformat(), 2000, 2005, 1995, 2000),
                Candle((START + timedelta(minutes=10)).isoformat(),
                       2000, 2021, 1995, 2018),
            ],
            "M15": make_rows(15, 2),
            "H1": make_rows(60, 2),
        }
        with patch("friday2_plan_replay.PLAN_ANALYZERS", {
            plan: candidate_analyzer(plan) for plan in "ABC"
        }):
            report = run_plan_performance_replay(data)

        for plan in "ABC":
            self.assertEqual(report["summaries"][plan]["closed_trade_count"], 0)
            self.assertEqual(report["summaries"][plan]["unavailable_path_count"], 1)
            self.assertIsNone(report["summaries"][plan]["expectancy_r"])

    def test_candidate_replay_timing_is_exposed_by_performance_report(self):
        data = {"M5": [], "M15": [], "H1": []}
        with patch("friday2_plan_replay.PLAN_ANALYZERS", {
            plan: (lambda sliced, now, **kwargs: {"status": "WAIT", "reason": "none"})
            for plan in "ABC"
        }):
            report = run_plan_performance_replay(data)
        self.assertIsInstance(report["candidate_replay_elapsed_seconds"], float)
        self.assertGreaterEqual(report["candidate_replay_elapsed_seconds"], 0.0)

    def test_no_candidates_remain_not_evaluated(self):
        data = {"M5": [], "M15": [], "H1": []}
        with patch("friday2_plan_replay.PLAN_ANALYZERS", {
            plan: (lambda sliced, now, **kwargs: {"status": "WAIT", "reason": "none"})
            for plan in "ABC"
        }):
            report = run_plan_performance_replay(data)
        for plan in "ABC":
            self.assertEqual(report["summaries"][plan]["status"], "NOT_EVALUATED")
            self.assertIsNone(report["summaries"][plan]["expectancy_r"])


if __name__ == "__main__":
    unittest.main()
