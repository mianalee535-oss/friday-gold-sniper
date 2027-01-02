"""Tests for cross-framework evidence aggregation."""
import unittest
from friday2_framework_intelligence import aggregate_framework_evidence


def obs(framework, direction, observation_id, observed_at="2027-01-01T00:20:00Z"):
    return {
        "framework": framework, "direction": direction,
        "observation_id": observation_id, "observed_at": observed_at,
        "classification": "TEST_OBSERVATION", "source_id": "SRC-1",
        "provenance": "CLOSED_OHLC_V1", "timeframe": "M15",
    }


class FrameworkIntelligenceTests(unittest.TestCase):
    def test_two_distinct_frameworks_can_align_without_probability(self):
        result = aggregate_framework_evidence([
            obs("AUCTION", "BULLISH", "a1"),
            obs("STRUCTURE", "BULLISH", "s1"),
            obs("STRUCTURE", "BULLISH", "s2", "2027-01-01T00:21:00Z"),
        ], "2027-01-01T00:22:00Z")
        self.assertEqual(result["alignment"], "ALIGNED_BULLISH")
        self.assertEqual(result["directional_framework_count"], 2)
        self.assertNotIn("probability", result)
        self.assertFalse(result["actionable"])

    def test_multiple_observations_from_one_framework_are_not_multiple_votes(self):
        result = aggregate_framework_evidence([
            obs("WYCKOFF", "BEARISH", "w1"),
            obs("WYCKOFF", "BEARISH", "w2", "2027-01-01T00:21:00Z"),
        ], "2027-01-01T00:22:00Z")
        self.assertEqual(result["alignment"], "SINGLE_FRAMEWORK")
        self.assertEqual(result["directional_framework_count"], 1)

    def test_cross_framework_disagreement_is_preserved(self):
        result = aggregate_framework_evidence([
            obs("AUCTION", "BULLISH", "a1"),
            obs("STRUCTURE", "BEARISH", "s1"),
        ], "2027-01-01T00:22:00Z")
        self.assertEqual(result["alignment"], "CROSS_FRAMEWORK_DISAGREEMENT")
        self.assertEqual(result["direction"], "UNRESOLVED")

    def test_conflict_inside_one_framework_blocks_alignment(self):
        result = aggregate_framework_evidence([
            obs("AUCTION", "BULLISH", "a1"),
            obs("AUCTION", "BEARISH", "a2", "2027-01-01T00:21:00Z"),
            obs("STRUCTURE", "BULLISH", "s1"),
        ], "2027-01-01T00:22:00Z")
        self.assertEqual(result["alignment"], "FRAMEWORK_CONFLICT")
        self.assertEqual(result["frameworks"][0]["state"], "CONFLICTED")

    def test_stale_evidence_is_retained_but_not_counted(self):
        result = aggregate_framework_evidence([
            obs("AUCTION", "BULLISH", "old", "2027-01-01T00:00:00Z"),
        ], "2027-01-01T01:00:00Z", stale_after_seconds=600)
        self.assertEqual(result["alignment"], "INSUFFICIENT")
        self.assertEqual(result["frameworks"][0]["state"], "STALE")
        self.assertEqual(result["observations"][0]["state"], "STALE")

    def test_neutral_and_empty_evidence_are_not_directional(self):
        neutral = aggregate_framework_evidence(
            [obs("VOLATILITY", "NEUTRAL", "v1")], "2027-01-01T00:22:00Z")
        empty = aggregate_framework_evidence([], "2027-01-01T00:22:00Z")
        self.assertEqual(neutral["alignment"], "NEUTRAL")
        self.assertEqual(empty["alignment"], "INSUFFICIENT")

    def test_future_duplicate_and_unprovenanced_observations_fail_closed(self):
        future = aggregate_framework_evidence(
            [obs("AUCTION", "BULLISH", "a1", "2027-01-01T00:30:00Z")],
            "2027-01-01T00:22:00Z")
        duplicate = aggregate_framework_evidence(
            [obs("AUCTION", "BULLISH", "a1"), obs("STRUCTURE", "BULLISH", "a1")],
            "2027-01-01T00:22:00Z")
        missing = obs("AUCTION", "BULLISH", "a1")
        del missing["provenance"]
        unprovenanced = aggregate_framework_evidence([missing], "2027-01-01T00:22:00Z")
        self.assertEqual(future["status"], "UNAVAILABLE")
        self.assertEqual(duplicate["status"], "UNAVAILABLE")
        self.assertEqual(unprovenanced["status"], "UNAVAILABLE")

    def test_invalid_capacity_and_bad_direction_fail_closed(self):
        self.assertEqual(aggregate_framework_evidence(
            [], "2027-01-01T00:22:00Z", max_observations=0)["status"], "UNAVAILABLE")
        invalid = obs("AUCTION", "SIDEWAYS", "a1")
        self.assertEqual(aggregate_framework_evidence(
            [invalid], "2027-01-01T00:22:00Z")["status"], "UNAVAILABLE")

    def test_unhashable_framework_and_direction_fail_closed(self):
        bad_framework = obs("AUCTION", "BULLISH", "a1")
        bad_framework["framework"] = ["AUCTION"]
        bad_direction = obs("AUCTION", "BULLISH", "a2")
        bad_direction["direction"] = ["BULLISH"]
        self.assertEqual(aggregate_framework_evidence(
            [bad_framework], "2027-01-01T00:22:00Z")["status"], "UNAVAILABLE")
        self.assertEqual(aggregate_framework_evidence(
            [bad_direction], "2027-01-01T00:22:00Z")["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
