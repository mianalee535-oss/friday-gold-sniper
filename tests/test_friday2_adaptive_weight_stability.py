import unittest

from friday2_adaptive_weight_stability import audit_adaptive_weight_stability


def snapshot(day, a, b, count=20):
    return {
        "status": "READY", "as_of": f"2027-01-0{day}T00:00:00Z",
        "regime": "TRENDING_UP", "sample_count": count,
        "weights": [
            {"source_group_id": 1, "weight": a},
            {"source_group_id": 2, "weight": b},
        ],
        "research_only": True, "actionable": False,
        "probabilities_available": False,
    }


class AdaptiveWeightStabilityTests(unittest.TestCase):
    def test_measures_chronological_drift_without_inventing_verdict(self):
        result = audit_adaptive_weight_stability([
            snapshot(1, 0.6, 0.4), snapshot(2, 0.55, 0.45), snapshot(3, 0.7, 0.3)
        ])
        self.assertEqual(result["status"], "MEASURED")
        self.assertEqual(result["tolerance_assessment"], "NOT_ASSESSED")
        self.assertAlmostEqual(result["max_abs_weight_drift"], 0.15)
        self.assertEqual(result["comparison_count"], 2)
        self.assertTrue(result["research_only"])
        self.assertFalse(result["actionable"])

    def test_explicit_caller_tolerance_controls_assessment(self):
        snapshots = [snapshot(1, 0.6, 0.4), snapshot(2, 0.55, 0.45),
                     snapshot(3, 0.7, 0.3)]
        within = audit_adaptive_weight_stability(snapshots, max_abs_weight_drift=0.2)
        exceeds = audit_adaptive_weight_stability(snapshots, max_abs_weight_drift=0.1)
        self.assertEqual(within["tolerance_assessment"], "WITHIN_CALLER_TOLERANCE")
        self.assertEqual(exceeds["tolerance_assessment"], "EXCEEDS_CALLER_TOLERANCE")

    def test_insufficient_snapshots_fail_closed(self):
        result = audit_adaptive_weight_stability([snapshot(1, 0.6, 0.4)])
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(result["comparisons"], [])

    def test_regime_or_group_changes_are_not_compared(self):
        changed_regime = snapshot(2, 0.6, 0.4)
        changed_regime["regime"] = "RANGING"
        self.assertEqual(audit_adaptive_weight_stability([
            snapshot(1, 0.6, 0.4), changed_regime, snapshot(3, 0.6, 0.4)
        ])["status"], "UNAVAILABLE")
        changed_groups = snapshot(2, 0.6, 0.4)
        changed_groups["weights"][1]["source_group_id"] = 3
        self.assertEqual(audit_adaptive_weight_stability([
            snapshot(1, 0.6, 0.4), changed_groups, snapshot(3, 0.6, 0.4)
        ])["status"], "UNAVAILABLE")

    def test_rejects_nonchronological_or_unnormalized_snapshots(self):
        self.assertEqual(audit_adaptive_weight_stability([
            snapshot(2, 0.6, 0.4), snapshot(1, 0.6, 0.4), snapshot(3, 0.6, 0.4)
        ])["status"], "UNAVAILABLE")
        self.assertEqual(audit_adaptive_weight_stability([
            snapshot(1, 0.6, 0.4), snapshot(2, 0.6, 0.3), snapshot(3, 0.6, 0.4)
        ])["status"], "UNAVAILABLE")

    def test_invalid_snapshot_flags_and_tolerance_fail_closed(self):
        bad = snapshot(2, 0.6, 0.4)
        bad["actionable"] = True
        self.assertEqual(audit_adaptive_weight_stability([
            snapshot(1, 0.6, 0.4), bad, snapshot(3, 0.6, 0.4)
        ])["status"], "UNAVAILABLE")
        self.assertEqual(audit_adaptive_weight_stability([
            snapshot(1, 0.6, 0.4), snapshot(2, 0.6, 0.4), snapshot(3, 0.6, 0.4)
        ], max_abs_weight_drift=1.1)["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
