"""Tests for bounded quarterly integrated-engine diagnostics."""
import unittest
from unittest.mock import patch

from friday2_integrated_replay_cli import run_quarter_samples


class IntegratedReplayCliTests(unittest.TestCase):
    def test_runs_four_bounded_windows_and_fails_closed_without_context(self):
        calls = []

        def fake_replay(data, historical_context_provider, start_time, end_time, max_history):
            calls.append((start_time, end_time, historical_context_provider(start_time), max_history))
            return {
                "status": "COMPLETED_DIAGNOSTIC",
                "decision_count": 10,
                "eligible_decision_count": 0,
                "blocked_or_no_candidate_count": 10,
                "decisions": [{
                    "result": {
                        "global_risk": {"status": "UNAVAILABLE"},
                        "chaos_shield": {"status": "CLEAR"},
                        "trap_diagnostics": {"status": "CLEAR"},
                        "h4_context": {"bias": "NEUTRAL"},
                        "plans": {
                            "baseline": {"status": "WAIT"},
                            "plan_a": {"status": "WAIT"},
                            "plan_b": {"status": "WAIT"},
                            "plan_c": {"status": "WAIT"},
                        },
                    }
                }],
                "exit_simulation": {"signal_count": 0},
                "execution_simulation": "NOT_AVAILABLE",
            }

        with patch("friday2_integrated_replay_cli.run_integrated_replay",
                   side_effect=fake_replay):
            report = run_quarter_samples({"M5": [], "M15": [], "H1": [], "H4": []},
                                         year=2026, days_per_quarter=1)

        self.assertEqual([x["fold"] for x in report["folds"]], ["Q1", "Q2", "Q3", "Q4"])
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(x[2] == {
            "session_status": "UNAVAILABLE", "news_status": "UNAVAILABLE"
        } for x in calls))
        self.assertTrue(all(x[3] == {
            "M5": 180, "M15": 180, "H1": 120, "H4": 120
        } for x in calls))
        self.assertEqual(report["history_limits"], {
            "M5": 180, "M15": 180, "H1": 120, "H4": 120
        })
        self.assertTrue(all(x["eligible_decision_count"] == 0 for x in report["folds"]))
        self.assertTrue(all(x["global_risk_status_counts"] == {"UNAVAILABLE": 1}
                            for x in report["folds"]))
        self.assertFalse(report["live_trading_approved"])

    def test_rejects_invalid_year_and_sample_days(self):
        for year in (True, 1969, 9999):
            with self.subTest(year=year):
                with self.assertRaises(ValueError):
                    run_quarter_samples({}, year=year)
        for days in (True, 0, 8):
            with self.subTest(days=days):
                with self.assertRaises(ValueError):
                    run_quarter_samples({}, days_per_quarter=days)

    def test_unexpected_eligible_entry_is_a_hard_failure(self):
        def unsafe_replay(*args, **kwargs):
            return {"eligible_decision_count": 1}
        with patch("friday2_integrated_replay_cli.run_integrated_replay",
                   side_effect=unsafe_replay):
            with self.assertRaisesRegex(RuntimeError, "unexpectedly allowed entries"):
                run_quarter_samples({"M5": [], "M15": [], "H1": [], "H4": []})


if __name__ == "__main__":
    unittest.main()
