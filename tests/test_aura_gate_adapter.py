"""Tests for AURA critical-gate status assembly."""
import unittest
from types import SimpleNamespace

from aura_gate_adapter import assemble_gate_statuses
from aura_session import verify_session_schedule
from aura_news import verify_news_risk


class AURAGateAdapterTests(unittest.TestCase):
    def test_all_verified_open_clear_gates(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=False),
            execution_state="VERIFIED")
        self.assertEqual(set(result.values()), {"VERIFIED"})

    def test_closed_session_is_blocked(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open=False),
            SimpleNamespace(state="VERIFIED", blocked=False))
        self.assertEqual(result["session"], "BLOCKED")

    def test_news_blackout_is_blocked(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=True))
        self.assertEqual(result["news"], "BLOCKED")

    def test_missing_market_data_is_unavailable(self):
        result = assemble_gate_statuses(
            None, SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=False))
        self.assertEqual(result["market_data"], "UNAVAILABLE")

    def test_invalid_session_flag_is_unavailable(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open="yes"),
            SimpleNamespace(state="VERIFIED", blocked=False))
        self.assertEqual(result["session"], "UNAVAILABLE")

    def test_invalid_news_flag_is_unavailable(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=0))
        self.assertEqual(result["news"], "UNAVAILABLE")

    def test_execution_defaults_to_unavailable(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=False))
        self.assertEqual(result["execution"], "UNAVAILABLE")

    def test_real_session_and_news_reports_map_to_blocked_gates(self):
        weekly = {str(i): [] for i in range(7)}
        weekly["0"] = [{"name": "DAY", "open": "08:00", "close": "17:00"}]
        session = verify_session_schedule(
            "2027-01-04T10:02:00Z", "XAUUSD", {
                "source_status": "VERIFIED", "source_id": "calendar-v1",
                "version": "2027.1", "instrument": "XAUUSD", "timezone": "UTC",
                "published_at": "2027-01-04T09:59:00Z",
                "valid_from": "2027-01-01", "valid_until": "2027-12-31",
                "weekly_sessions": weekly, "holidays": [], "max_age_seconds": 604800})
        news = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD", {
                "source_status": "VERIFIED", "source_id": "news-v1",
                "version": "2027.1", "instrument_scope": ["XAUUSD"],
                "published_at": "2027-01-04T09:59:00Z", "max_age_seconds": 900,
                "events": [{
                    "event_id": "cpi-1", "title": "CPI", "impact": "HIGH",
                    "scheduled_at": "2027-01-04T10:00:00Z",
                    "affected_instruments": ["XAUUSD"],
                    "blackout_before_seconds": 300, "blackout_after_seconds": 600}]})
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"), session, news)
        self.assertEqual(result["session"], "VERIFIED")
        self.assertEqual(result["news"], "BLOCKED")

    def test_unhashable_execution_state_fails_closed(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=False),
            execution_state=[])
        self.assertEqual(result["execution"], "UNAVAILABLE")

    def test_unverified_execution_state_cannot_be_promoted(self):
        result = assemble_gate_statuses(
            SimpleNamespace(state="VERIFIED"),
            SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=False),
            execution_state="verified")
        self.assertEqual(result["execution"], "UNAVAILABLE")

    def test_report_property_exception_fails_closed(self):
        class BrokenReport:
            @property
            def state(self):
                raise RuntimeError("untrusted report property")

        result = assemble_gate_statuses(
            BrokenReport(),
            SimpleNamespace(state="VERIFIED", is_open=True),
            SimpleNamespace(state="VERIFIED", blocked=False))
        self.assertEqual(result["market_data"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
