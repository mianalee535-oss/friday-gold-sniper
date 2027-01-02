"""Tests for framework source dependence and unknown-source handling."""
import unittest
from friday2_source_independence import audit_framework_source_independence


def obs(framework, source, oid):
    return {"framework": framework, "source_id": source, "observation_id": oid}


class SourceIndependenceTests(unittest.TestCase):
    def test_shared_raw_inputs_are_grouped_across_frameworks(self):
        observations = [obs("AUCTION", "profile", "a1"),
                        obs("STRUCTURE", "ohlc", "s1")]
        registry = {
            "profile": {"source_status": "VERIFIED", "source_family": "chart-feed",
                        "input_ids": ["gold-m15-2027-01-02"]},
            "ohlc": {"source_status": "VERIFIED", "source_family": "raw-candles",
                     "input_ids": ["gold-m15-2027-01-02"]},
        }
        result = audit_framework_source_independence(observations, registry)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(len(result["overlap_pairs"]), 1)
        self.assertEqual(result["overlap_pairs"][0]["shared_input_ids"],
                         ["gold-m15-2027-01-02"])
        self.assertEqual(result["independent_source_groups"], 1)

    def test_disjoint_attested_inputs_are_not_declared_dependent(self):
        observations = [obs("AUCTION", "a", "a1"), obs("WYCKOFF", "w", "w1")]
        registry = {
            "a": {"source_status": "VERIFIED", "source_family": "profile",
                  "input_ids": ["profile-snapshot-1"]},
            "w": {"source_status": "VERIFIED", "source_family": "event-feed",
                  "input_ids": ["event-stream-9"]},
        }
        result = audit_framework_source_independence(observations, registry)
        self.assertEqual(result["independent_source_groups"], 2)
        self.assertEqual(result["overlap_pairs"], [])
        self.assertTrue(all(x["independence_state"] == "NO_SHARED_INPUTS_DETECTED"
                            for x in result["frameworks"]))

    def test_missing_registry_is_unknown_not_independent(self):
        result = audit_framework_source_independence([obs("VOLATILITY", "missing", "v1")], {})
        self.assertEqual(result["unknown_frameworks"], ["VOLATILITY"])
        self.assertIsNone(result["independent_source_groups"])
        self.assertEqual(result["frameworks"][0]["independence_state"], "UNKNOWN")

    def test_invalid_duplicate_inputs_and_records_fail_closed(self):
        duplicate = {"source_status": "VERIFIED", "source_family": "feed",
                     "input_ids": ["x", "x"]}
        self.assertEqual(audit_framework_source_independence(
            [obs("AUCTION", "src", "a1")], {"src": duplicate})["status"], "UNAVAILABLE")
        self.assertEqual(audit_framework_source_independence(
            [obs("AUCTION", "src", "a1"), obs("STRUCTURE", "src", "a1")], {})["status"],
            "UNAVAILABLE")
        self.assertEqual(audit_framework_source_independence([None], {})["status"], "UNAVAILABLE")

    def test_multiple_overlapping_families_form_dependency_component(self):
        observations = [obs("AUCTION", "a", "a1"), obs("WYCKOFF", "w", "w1"),
                        obs("STRUCTURE", "s", "s1")]
        registry = {
            "a": {"source_status": "VERIFIED", "source_family": "A", "input_ids": ["x"]},
            "w": {"source_status": "VERIFIED", "source_family": "W", "input_ids": ["x", "y"]},
            "s": {"source_status": "VERIFIED", "source_family": "S", "input_ids": ["y"]},
        }
        result = audit_framework_source_independence(observations, registry)
        self.assertEqual(len(result["groups"]), 1)
        self.assertEqual(result["groups"][0]["source_families"], ["A", "S", "W"])


if __name__ == "__main__":
    unittest.main()
