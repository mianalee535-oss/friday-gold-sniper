"""Tests for evidence-only MARKET RADAR event lifecycles."""
import unittest
from friday2_event_lifecycle import build_event_lifecycles


def event(time, kind="LEVEL_PROXIMITY", direction="UNRESOLVED"):
    return {"time": time, "event_type": kind, "level_price": 2000.0,
            "level_kind": "BUY_SIDE", "level_source": "SWING",
            "level_provenance": "OHLC_CONFIRMED",
            "directional_hypothesis": direction}


class EventLifecycleTests(unittest.TestCase):
    def test_detected_and_developing_states(self):
        events = [event("2027-01-01T00:00:00Z"),
                  event("2027-01-01T00:05:00Z", "BUY_SIDE_SWEEP_REJECTION", "DOWN")]
        result = build_event_lifecycles(events)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["lifecycles"][0]["state"], "DEVELOPING")
        self.assertFalse(result["actionable"])
        self.assertIsNone(result["lifecycles"][0]["probability"])

    def test_repeated_evidence_is_not_trade_confirmation(self):
        events = [event("2027-01-01T00:00:00Z", "BUY_SIDE_SWEEP_REJECTION", "DOWN"),
                  event("2027-01-01T00:05:00Z", "RANGE_EXPANSION_DISPLACEMENT", "DOWN")]
        item = build_event_lifecycles(events)["lifecycles"][0]
        self.assertEqual(item["state"], "REPEATED_EVIDENCE")
        self.assertEqual(item["outcome"], "NOT_EVALUATED")

    def test_conflicting_direction_is_preserved(self):
        events = [event("2027-01-01T00:00:00Z", "BUY_SIDE_SWEEP_REJECTION", "DOWN"),
                  event("2027-01-01T00:05:00Z", "BUY_SIDE_BREAK_ACCEPTANCE_CANDIDATE", "UP")]
        self.assertEqual(build_event_lifecycles(events)["lifecycles"][0]["state"], "CONFLICTED")

    def test_stale_is_not_called_invalidated(self):
        events = [event("2027-01-01T00:00:00Z")]
        result = build_event_lifecycles(events, as_of="2027-01-01T01:00:00Z",
                                        stale_after_seconds=600)
        item = result["lifecycles"][0]
        self.assertEqual(item["state"], "STALE")
        self.assertEqual(item["underlying_state"], "DETECTED")
        self.assertEqual(item["outcome"], "NOT_EVALUATED")

    def test_invalid_order_or_as_of_fails_closed(self):
        events = [event("2027-01-01T00:05:00Z"), event("2027-01-01T00:00:00Z")]
        self.assertEqual(build_event_lifecycles(events)["status"], "UNAVAILABLE")
        self.assertEqual(build_event_lifecycles(
            [event("2027-01-01T00:05:00Z")],
            as_of="2027-01-01T00:00:00Z")["status"], "UNAVAILABLE")

    def test_missing_provenance_fails_closed(self):
        item = event("2027-01-01T00:00:00Z")
        del item["level_provenance"]
        self.assertEqual(build_event_lifecycles([item])["status"], "UNAVAILABLE")

    def test_invalid_capacity_and_non_record_events_fail_closed(self):
        self.assertEqual(build_event_lifecycles([], max_events=0)["status"], "UNAVAILABLE")
        self.assertEqual(build_event_lifecycles([], max_events=True)["status"], "UNAVAILABLE")
        self.assertEqual(build_event_lifecycles([None])["status"], "UNAVAILABLE")
        self.assertEqual(build_event_lifecycles([event("2027-01-01T00:00:00Z")],
                                                max_events=0)["status"], "UNAVAILABLE")

    def test_empty_history_is_valid_but_not_a_signal(self):
        result = build_event_lifecycles([])
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["lifecycle_count"], 0)
        self.assertFalse(result["actionable"])


if __name__ == "__main__":
    unittest.main()
