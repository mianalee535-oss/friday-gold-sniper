"""Tests for provenance-preserving economic event reconciliation."""
import unittest

from friday2_news_reconcile import (
    ReconciliationUnavailable, reconcile_event_sources,
)


HASH_A = "a" * 64
HASH_B = "b" * 64


class NewsReconciliationTests(unittest.TestCase):
    def test_possible_cross_source_match_is_flagged_not_deduplicated(self):
        payloads = {
            "bea_schedule_2027": {
                "source_id": "bea_schedule_2027", "source_sha256": HASH_A,
                "events": [{
                    "source_id": "bea_schedule_2027", "title": "Employment Situation",
                    "date": "2027-01-08", "local_time": "08:30",
                    "timezone": None, "timestamp": None,
                    "time_basis": "SOURCE_LOCAL_TIMEZONE_UNSPECIFIED",
                }],
            },
            "bls_official_ical": {
                "source_id": "bls_official_ical", "source_sha256": HASH_B,
                "events": [{
                    "source_id": "bls_official_ical", "title": "Employment Situation",
                    "date": "2027-01-08", "local_time": None,
                    "timezone": "US-Eastern", "timestamp": 1799415000,
                    "time_basis": "UTC_TIMESTAMP",
                }],
            },
        }
        result = reconcile_event_sources(payloads)
        self.assertEqual(result["event_count"], 2)
        self.assertEqual(len(result["possible_cross_source_matches"]), 1)
        self.assertEqual(result["deduplication"], "NONE_UNCERTAIN_MATCHES_PRESERVED")
        self.assertTrue(all("POSSIBLE_CROSS_SOURCE_MATCH" in event["reconciliation_flags"]
                            for event in result["events"]))
        self.assertTrue(all("TIME_BASIS_NOT_COMPARABLE" in event["reconciliation_flags"]
                            for event in result["events"]))
        self.assertEqual(result["trading_clearance"], "NEVER_GRANTED")

    def test_source_hash_must_be_valid_sha256(self):
        payload = {"source_id": "bls", "source_sha256": "bad",
                   "events": [{"source_id": "bls", "title": "CPI", "date": "2027-01-01"}]}
        with self.assertRaises(ReconciliationUnavailable):
            reconcile_event_sources({"bls": payload})

    def test_source_and_event_identity_must_match(self):
        payload = {"source_id": "bls", "source_sha256": HASH_A,
                   "events": [{"source_id": "bea", "title": "CPI", "date": "2027-01-01"}]}
        with self.assertRaises(ReconciliationUnavailable):
            reconcile_event_sources({"bls": payload})

    def test_invalid_dates_and_empty_payloads_fail_closed(self):
        with self.assertRaises(ReconciliationUnavailable):
            reconcile_event_sources({})
        payload = {"source_id": "bls", "source_sha256": HASH_A,
                   "events": [{"source_id": "bls", "title": "CPI", "date": "2027-99-99"}]}
        with self.assertRaises(ReconciliationUnavailable):
            reconcile_event_sources({"bls": payload})


if __name__ == "__main__":
    unittest.main()
