import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from friday2_plan_performance_cli import run_quarter_plan_samples


PROVENANCE = {
    "provenance": {
        tf: {"source_id": f"archive-{tf}", "price_side": "BID"}
        for tf in ("M5", "M15", "H1")
    },
    "coverage": {"status": "STRUCTURAL_ONLY"},
    "session_interpretation": "NOT_ASSESSED",
}


class PlanPerformanceCliTests(unittest.TestCase):
    def test_runs_four_bounded_samples_and_preserves_fail_closed_flags(self):
        expected = {
            "summaries": {plan: {"status": "NOT_EVALUATED"} for plan in "ABC"},
            "trades": {plan: [] for plan in "ABC"},
            "candidate_diagnostics": {
                plan: {
                    "analyzer_elapsed_seconds": 0.1,
                    "average_analyzer_ms_per_decision": 1.0,
                    "decision_count": 100,
                } for plan in "ABC"
            },
            "candidate_replay_elapsed_seconds": 0.35,
            "live_trading_approved": False,
        }
        with patch("friday2_plan_performance_cli.run_plan_performance_replay",
                   return_value=expected) as replay:
            report = run_quarter_plan_samples(
                {"M5": [], "M15": [], "H1": []}, PROVENANCE,
                year=2026, days_per_quarter=2,
            )

        self.assertEqual(report["status"], "PLAN_SEPARATED_QUARTER_SAMPLES_COMPLETED")
        self.assertEqual([fold["fold"] for fold in report["folds"]],
                         ["Q1", "Q2", "Q3", "Q4"])
        self.assertEqual(replay.call_count, 4)
        self.assertEqual(report["folds"][0]["window_start_utc"],
                         "2026-01-01T00:00:00+00:00")
        self.assertEqual(report["folds"][0]["window_end_exclusive_utc"],
                         "2026-01-03T00:00:00+00:00")
        self.assertFalse(report["full_year_evaluation"])
        self.assertFalse(report["live_trading_approved"])
        self.assertFalse(report["costs_modelled"])
        self.assertEqual(report["folds"][0]["candidate_replay_elapsed_seconds"], 0.35)
        self.assertEqual(
            report["folds"][0]["candidate_analyzer_timing"]["B"]["decision_count"], 100
        )

    def test_missing_or_unattested_plan_timeframe_provenance_fails_closed(self):
        bad = {"provenance": dict(PROVENANCE["provenance"])}
        del bad["provenance"]["H1"]
        with self.assertRaisesRegex(ValueError, "H1 source provenance"):
            run_quarter_plan_samples({}, bad)

        unknown = {"provenance": dict(PROVENANCE["provenance"])}
        unknown["provenance"]["M5"] = {
            "source_id": "fixture", "price_side": "UNKNOWN"
        }
        with self.assertRaisesRegex(ValueError, "M5 source provenance"):
            run_quarter_plan_samples({}, unknown)

    def test_rejects_invalid_sample_window(self):
        with self.assertRaises(ValueError):
            run_quarter_plan_samples({}, PROVENANCE, days_per_quarter=8)


if __name__ == "__main__":
    unittest.main()
