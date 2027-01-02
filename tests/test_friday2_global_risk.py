"""Tests for the fail-closed global session/news risk gate."""
from datetime import datetime, timedelta, timezone
import unittest

from friday2_global_risk import assess_global_risk


class GlobalRiskTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
        self.checked = (self.now - timedelta(minutes=5)).isoformat()

    def test_fresh_clear_news_and_open_session_allow(self):
        result = assess_global_risk(self.now, "OPEN", "CLEAR", self.checked,
                                    news_coverage_attested=True)
        self.assertTrue(result["allow_new_entries"])
        self.assertEqual(result["status"], "CLEAR")

    def test_clear_single_provider_without_coverage_attestation_fails_closed(self):
        result = assess_global_risk(self.now, "OPEN", "CLEAR", self.checked)
        self.assertFalse(result["allow_new_entries"])
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertIn("coverage", result["reason"])

    def test_non_boolean_coverage_attestation_fails_closed(self):
        result = assess_global_risk(self.now, "OPEN", "CLEAR", self.checked,
                                    news_coverage_attested="yes")
        self.assertFalse(result["allow_new_entries"])

    def test_missing_session_fails_closed(self):
        result = assess_global_risk(self.now, "UNAVAILABLE", "CLEAR", self.checked)
        self.assertFalse(result["allow_new_entries"])
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_closed_session_blocks(self):
        result = assess_global_risk(self.now, "CLOSED", "CLEAR", self.checked)
        self.assertFalse(result["allow_new_entries"])
        self.assertEqual(result["status"], "BLOCKED")

    def test_missing_news_fails_closed(self):
        result = assess_global_risk(self.now, "OPEN", "UNAVAILABLE", self.checked)
        self.assertFalse(result["allow_new_entries"])

    def test_active_news_blocks(self):
        result = assess_global_risk(self.now, "OPEN", "BLOCKED", self.checked)
        self.assertEqual(result["status"], "BLOCKED")

    def test_stale_news_fails_closed(self):
        old = (self.now - timedelta(minutes=31)).isoformat()
        result = assess_global_risk(self.now, "OPEN", "CLEAR", old,
                                    news_coverage_attested=True)
        self.assertFalse(result["allow_new_entries"])
        self.assertIn("stale", result["reason"])

    def test_future_news_timestamp_fails_closed(self):
        future = (self.now + timedelta(minutes=1)).isoformat()
        self.assertFalse(assess_global_risk(
            self.now, "OPEN", "CLEAR", future
        )["allow_new_entries"])

    def test_naive_news_timestamp_fails_closed(self):
        self.assertFalse(assess_global_risk(
            self.now, "OPEN", "CLEAR", "2026-12-31T09:55:00"
        )["allow_new_entries"])

    def test_naive_now_fails_closed(self):
        self.assertFalse(assess_global_risk(
            datetime(2026, 12, 31, 10, 0), "OPEN", "CLEAR", self.checked
        )["allow_new_entries"])

    def test_invalid_status_fails_closed(self):
        self.assertFalse(assess_global_risk(
            self.now, "MAYBE", "CLEAR", self.checked
        )["allow_new_entries"])


if __name__ == "__main__":
    unittest.main()
