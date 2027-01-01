import unittest
from friday2_arbitration import arbitrate_candidates


def candidate(direction="BUY", entry=2000, stop=1995, target1=2007.5, target2=2010):
    if direction == "SELL":
        return {"status": "CANDIDATE", "signal": {
            "direction": "SELL", "entry": entry, "stop": stop,
            "target1": target1, "target2": target2}}
    return {"status": "CANDIDATE", "signal": {
        "direction": "BUY", "entry": entry, "stop": stop,
        "target1": target1, "target2": target2}}


class ArbitrationTests(unittest.TestCase):
    def test_no_candidate(self):
        self.assertEqual(arbitrate_candidates({"A": {"status": "WAIT"}})["status"],
                         "NO_CANDIDATE")

    def test_single_candidate_selected(self):
        result = arbitrate_candidates({"A": candidate()})
        self.assertEqual(result["status"], "SELECTED")
        self.assertEqual(result["selected"], "A")

    def test_opposite_direction_conflict_rejected(self):
        sell = candidate("SELL", entry=2000, stop=2005, target1=1992.5, target2=1990)
        result = arbitrate_candidates({"A": candidate(), "B": sell})
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertIsNone(result["selected"])

    def test_same_direction_multiple_plans_rejected_until_priority_calibrated(self):
        result = arbitrate_candidates({"A": candidate(), "B": candidate(entry=2001,
            stop=1996, target1=2008.5, target2=2011)})
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertEqual(result["candidate_count"], 2)

    def test_stop_cap_enforced(self):
        result = arbitrate_candidates({"A": candidate(stop=1988)})
        self.assertEqual(result["status"], "NO_TRADE")

    def test_bad_levels_fail_closed(self):
        result = arbitrate_candidates({"A": candidate(target1=1999)})
        self.assertEqual(result["status"], "NO_TRADE")

    def test_candidate_without_signal_rejected(self):
        result = arbitrate_candidates({"A": {"status": "CANDIDATE"}})
        self.assertEqual(result["status"], "NO_TRADE")

    def test_nan_risk_level_fails_closed(self):
        result = arbitrate_candidates({"A": candidate(target2=float("nan"))})
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertIsNone(result["selected"])

    def test_infinite_risk_level_fails_closed(self):
        result = arbitrate_candidates({"A": candidate(target2=float("inf"))})
        self.assertEqual(result["status"], "NO_TRADE")
        self.assertIsNone(result["selected"])


if __name__ == "__main__":
    unittest.main()
