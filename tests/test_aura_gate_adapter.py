"""Tests for AURA critical-gate status assembly."""
import unittest
from types import SimpleNamespace

from aura_gate_adapter import assemble_gate_statuses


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


if __name__ == "__main__":
    unittest.main()
