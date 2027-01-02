import unittest

from friday2_adaptive_evidence_weighting import derive_adaptive_evidence_weights


def audit():
    return {
        "status": "READY", "research_only": True, "actionable": False,
        "unknown_frameworks": [],
        "groups": [
            {"group_id": 1, "frameworks": ["AUCTION", "STRUCTURE"]},
            {"group_id": 2, "frameworks": ["WYCKOFF"]},
        ],
    }


def row(framework, block, outcome, end="2027-01-01T01:00:00Z",
        regime="TRENDING_UP", decision="2027-01-01T00:00:00Z"):
    return {"framework": framework, "independent_block_id": block,
            "decision_time": decision, "label_end_time": end,
            "regime": regime, "outcome": outcome}


class AdaptiveEvidenceWeightingTests(unittest.TestCase):
    def test_weights_are_normalized_and_shared_frameworks_count_once(self):
        history = []
        for i in range(20):
            outcome = "DIRECTION_MATCH" if i < 16 else "DIRECTION_MISMATCH"
            history.extend([row("AUCTION", f"a{i}", outcome),
                            row("STRUCTURE", f"a{i}", outcome)])
            other = "DIRECTION_MATCH" if i < 8 else "DIRECTION_MISMATCH"
            history.append(row("WYCKOFF", f"w{i}", other))
        result = derive_adaptive_evidence_weights(
            history, audit(), "2027-01-02T00:00:00Z", "TRENDING_UP")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(len(result["weights"]), 2)
        self.assertEqual(result["weights"][0]["frameworks"], ["AUCTION", "STRUCTURE"])
        self.assertAlmostEqual(sum(x["weight"] for x in result["weights"]), 1.0, places=7)
        self.assertGreater(result["weights"][0]["weight"], result["weights"][1]["weight"])
        self.assertFalse(result["probabilities_available"])

    def test_future_labels_do_not_enter_weights(self):
        history = [row("AUCTION", f"a{i}", "DIRECTION_MATCH") for i in range(20)]
        history += [row("WYCKOFF", f"w{i}", "DIRECTION_MISMATCH",
                        end="2027-01-03T00:00:00Z") for i in range(40)]
        result = derive_adaptive_evidence_weights(
            history, audit(), "2027-01-02T00:00:00Z", "TRENDING_UP")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(len(result["weights"]), 1)
        self.assertEqual(result["weights"][0]["frameworks"], ["AUCTION", "STRUCTURE"])
        self.assertEqual(result["sample_count"], 20)

    def test_insufficient_samples_fail_closed(self):
        history = [row("AUCTION", f"a{i}", "DIRECTION_MATCH") for i in range(19)]
        result = derive_adaptive_evidence_weights(
            history, audit(), "2027-01-02T00:00:00Z", "TRENDING_UP")
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(result["weights"], [])

    def test_unknown_source_relationship_fails_closed(self):
        source = {**audit(), "unknown_frameworks": ["AUCTION"]}
        result = derive_adaptive_evidence_weights(
            [row("AUCTION", f"a{i}", "DIRECTION_MATCH") for i in range(20)],
            source, "2027-01-02T00:00:00Z", "TRENDING_UP")
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_conflicting_shared_group_block_is_excluded(self):
        history = []
        for i in range(20):
            history.append(row("AUCTION", f"a{i}", "DIRECTION_MATCH"))
            history.append(row("STRUCTURE", f"a{i}", "DIRECTION_MISMATCH" if i == 0
                               else "DIRECTION_MATCH"))
        result = derive_adaptive_evidence_weights(
            history, audit(), "2027-01-02T00:00:00Z", "TRENDING_UP")
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")

    def test_duplicate_record_rejected(self):
        sample = row("AUCTION", "a1", "DIRECTION_MATCH")
        result = derive_adaptive_evidence_weights(
            [sample, sample], audit(), "2027-01-02T00:00:00Z", "TRENDING_UP")
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_invalid_inputs_fail_closed(self):
        result = derive_adaptive_evidence_weights(
            [], audit(), "not-a-date", "TRENDING_UP")
        self.assertEqual(result["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
