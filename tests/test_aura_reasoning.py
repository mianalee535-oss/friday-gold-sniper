"""Tests for A.U.R.A.'s independent evidence arbitration core."""
import unittest

from aura_reasoning import reason_over_market


def finding(family, direction="BULLISH", status="VERIFIED", source=None):
    return {"family": family, "direction": direction, "status": status,
            "evidence": ["fixture observation"], "source_id": source or family + "-1"}


class AURAReasoningTests(unittest.TestCase):
    def test_two_independent_families_create_research_candidate(self):
        result = reason_over_market(
            [finding("structure"), finding("auction")], {})
        self.assertEqual(result.state, "RESEARCH_CANDIDATE")
        self.assertEqual(result.bias, "BULLISH")
        self.assertFalse(result.actionable)

    def test_repeated_same_family_does_not_fake_independence(self):
        result = reason_over_market(
            [finding("structure", source="a"), finding("structure", source="b")], {})
        self.assertEqual(result.state, "NO_TRADE")

    def test_shared_source_across_families_does_not_fake_independence(self):
        result = reason_over_market(
            [finding("structure", source="same-candle-source"),
             finding("auction", source="same-candle-source")], {})
        self.assertEqual(result.state, "NO_TRADE")
        self.assertTrue(any("evidence origins" in x for x in result.reasons))

    def test_conflicting_verified_families_return_no_direction(self):
        result = reason_over_market(
            [finding("structure", "BULLISH"), finding("auction", "BEARISH")], {})
        self.assertEqual(result.state, "CONFLICT")
        self.assertEqual(result.bias, "UNRESOLVED")

    def test_observed_only_findings_do_not_count_as_verified(self):
        result = reason_over_market(
            [finding("structure", status="OBSERVED"),
             finding("auction", status="VERIFIED")], {})
        self.assertEqual(result.state, "NO_TRADE")

    def test_missing_critical_gate_keeps_candidate_research_only(self):
        result = reason_over_market(
            [finding("structure"), finding("auction")],
            {"market_data": "VERIFIED", "session": "VERIFIED",
             "news": "VERIFIED"})
        self.assertEqual(result.state, "RESEARCH_CANDIDATE")
        self.assertFalse(result.actionable)
        self.assertTrue(any("execution" in x for x in result.reasons))

    def test_blocked_gate_is_explicit_in_research_candidate_reason(self):
        result = reason_over_market(
            [finding("structure"), finding("auction")],
            {"market_data": "VERIFIED", "session": "BLOCKED",
             "news": "VERIFIED", "execution": "UNAVAILABLE"})
        self.assertEqual(result.state, "RESEARCH_CANDIDATE")
        self.assertFalse(result.actionable)
        self.assertTrue(any("session=BLOCKED" in x for x in result.reasons))
        self.assertTrue(any("execution=UNAVAILABLE" in x for x in result.reasons))

    def test_all_gates_verified_still_not_actionable_in_first_slice(self):
        gates = {name: "VERIFIED" for name in
                 ("market_data", "session", "news", "execution")}
        result = reason_over_market(
            [finding("structure"), finding("auction")], gates)
        self.assertEqual(result.state, "RESEARCH_CANDIDATE")
        self.assertFalse(result.actionable)

    def test_malformed_finding_fails_closed(self):
        result = reason_over_market([{"family": "structure"}], {})
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(result.actionable)

    def test_null_evidence_fails_closed(self):
        result = reason_over_market(
            [{"family": "structure", "direction": "BULLISH",
              "status": "VERIFIED", "evidence": None, "source_id": "s1"}], {})
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unhashable_direction_fails_closed(self):
        result = reason_over_market(
            [{"family": "structure", "direction": ["BULLISH"],
              "status": "VERIFIED", "evidence": ["x"], "source_id": "s1"}], {})
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_non_iterable_findings_fails_closed(self):
        result = reason_over_market(None, {})
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_empty_findings_no_trade(self):
        result = reason_over_market([], {})
        self.assertEqual(result.state, "NO_TRADE")

    def test_invalid_independence_threshold_rejected(self):
        with self.assertRaises(ValueError):
            reason_over_market([], {}, min_independent_families=1)

    def test_oversized_findings_generator_is_bounded_and_unavailable(self):
        rows = (finding(f"family-{i}") for i in range(100))
        result = reason_over_market(rows, {}, max_findings=5)
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("5-finding limit" in issue for issue in result.reasons))

    def test_findings_iterator_runtime_error_fails_closed(self):
        def broken():
            yield finding("structure")
            raise RuntimeError("untrusted iterator failure")

        result = reason_over_market(broken(), {})
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("could not be read safely" in issue
                            for issue in result.reasons))

    def test_invalid_finding_limit_fails_closed(self):
        result = reason_over_market([], {}, max_findings=True)
        self.assertEqual(result.state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
