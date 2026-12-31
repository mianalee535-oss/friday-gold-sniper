"""Tests for deterministic integrated replay gate orchestration."""
import unittest
from datetime import datetime, timezone

from friday2_replay_pipeline import evaluate_replay_gates


def candidate(direction="BUY", signal_id="sig-1"):
    if direction == "BUY":
        signal = {"direction": "BUY", "entry": 2000.0, "stop": 1995.0,
                  "target1": 2007.5, "target2": 2010.0}
    else:
        signal = {"direction": "SELL", "entry": 2000.0, "stop": 2005.0,
                  "target1": 1992.5, "target2": 1990.0}
    signal["signal_id"] = signal_id
    return {"status": "CANDIDATE", "signal": signal, "signal_id": signal_id}


def empty_plans():
    return {"baseline": {"status": "WAIT"}, "plan_a": {"status": "WAIT"},
            "plan_b": {"status": "WAIT"}, "plan_c": {"status": "WAIT"}}


class ReplayPipelineTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
        self.chaos = {"status": "CLEAR", "reason": "fixture"}
        self.trap = {"status": "CLEAR", "entry_block": False}
        self.kw = dict(session_status="OPEN", news_status="CLEAR",
                       news_checked_at="2026-06-01T11:55:00+00:00",
                       decision_time=self.now, news_coverage_attested=True)

    def test_single_candidate_passes_all_verified_fixture_gates(self):
        plans = empty_plans()
        plans["plan_a"] = candidate()
        out = evaluate_replay_gates(plans, self.chaos, self.trap, **self.kw)
        self.assertTrue(out["eligible"])
        self.assertEqual(out["selected_plan"], "plan_a")
        self.assertFalse(out["h4_trade_filter_applied"])

    def test_multiple_candidates_are_rejected_by_arbitration(self):
        plans = empty_plans()
        plans["plan_a"] = candidate()
        plans["plan_b"] = candidate(signal_id="sig-2")
        out = evaluate_replay_gates(plans, self.chaos, self.trap, **self.kw)
        self.assertFalse(out["eligible"])
        self.assertEqual(out["arbitration"]["status"], "NO_TRADE")

    def test_chaos_blocks_candidate(self):
        plans = empty_plans()
        plans["baseline"] = candidate()
        out = evaluate_replay_gates(plans, {"status": "CHAOS"},
                                    self.trap, **self.kw)
        self.assertFalse(out["eligible"])
        self.assertEqual(out["plans"]["baseline"]["status"], "NO_TRADE")

    def test_unavailable_chaos_fails_closed(self):
        plans = empty_plans()
        plans["baseline"] = candidate()
        out = evaluate_replay_gates(plans, {"status": "UNAVAILABLE"},
                                    self.trap, **self.kw)
        self.assertFalse(out["eligible"])

    def test_trap_blocks_candidate(self):
        plans = empty_plans()
        plans["baseline"] = candidate()
        trap = {"status": "TRAP_WARNING", "entry_block": True,
                "reason": "fixture trap"}
        out = evaluate_replay_gates(plans, self.chaos, trap, **self.kw)
        self.assertFalse(out["eligible"])
        self.assertEqual(out["plans"]["baseline"]["status"], "NO_TRADE")

    def test_unavailable_news_or_session_blocks_candidate(self):
        plans = empty_plans()
        plans["baseline"] = candidate()
        kw = dict(self.kw, session_status="UNAVAILABLE")
        out = evaluate_replay_gates(plans, self.chaos, self.trap, **kw)
        self.assertFalse(out["eligible"])
        self.assertEqual(out["global_risk"]["status"], "UNAVAILABLE")

    def test_missing_detector_is_unavailable_not_candidate(self):
        out = evaluate_replay_gates({}, self.chaos, self.trap, **self.kw)
        self.assertFalse(out["eligible"])
        self.assertEqual(out["plans"]["baseline"]["status"], "UNAVAILABLE")

    def test_h4_is_informational_only(self):
        plans = empty_plans()
        plans["baseline"] = candidate()
        h4 = {"status": "READY", "bias": "BEARISH"}
        out = evaluate_replay_gates(plans, self.chaos, self.trap,
                                    h4_context=h4, **self.kw)
        self.assertTrue(out["eligible"])
        self.assertEqual(out["h4_context"]["bias"], "BEARISH")
        self.assertFalse(out["h4_trade_filter_applied"])

    def test_input_results_are_not_mutated(self):
        plans = empty_plans()
        plans["baseline"] = candidate()
        before = plans["baseline"]["status"]
        evaluate_replay_gates(plans, {"status": "CHAOS"}, self.trap, **self.kw)
        self.assertEqual(plans["baseline"]["status"], before)

    def test_naive_decision_time_rejected(self):
        kw = dict(self.kw, decision_time=datetime(2026, 6, 1, 12, 0))
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            evaluate_replay_gates(empty_plans(), self.chaos, self.trap, **kw)


if __name__ == "__main__":
    unittest.main()
