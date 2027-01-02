"""Tests for AURA's tamper-evident research ledger primitives."""
import copy
import unittest
from unittest import mock

from aura_ledger import build_ledger_entry, verify_ledger, GENESIS_HASH, canonical_event_id


class AURALedgerTests(unittest.TestCase):
    def first(self):
        return build_ledger_entry(
            sequence=1, event_id="evt-001", occurred_at="2027-01-01T10:00:00+00:00",
            instrument="XAUUSD", state="RESEARCH_CANDIDATE",
            snapshot={"bias": "BULLISH", "detectors": ["structure", "momentum"]})

    def test_canonical_event_id_normalizes_timezone_offsets(self):
        self.assertEqual(
            canonical_event_id("XAUUSD", "2027-01-01T10:00:00Z"),
            canonical_event_id("XAUUSD", "2027-01-01T11:00:00+01:00"))

    def test_canonical_event_id_rejects_naive_timestamp(self):
        with self.assertRaises(ValueError):
            canonical_event_id("XAUUSD", "2027-01-01T10:00:00")

    def test_canonical_event_id_rejects_timestamp_outside_utc_range(self):
        with self.assertRaises(ValueError):
            canonical_event_id("XAUUSD", "0001-01-01T00:00:00+14:00")

    def test_valid_single_entry_verifies(self):
        self.assertEqual(verify_ledger([self.first()]), (True, ()))

    def test_valid_chain_verifies(self):
        first = self.first()
        second = build_ledger_entry(
            sequence=2, event_id="evt-002", occurred_at="2027-01-01T10:15:00+00:00",
            instrument="XAUUSD", state="NO_TRADE", snapshot={"reason": "conflict"},
            previous_hash=first["record_hash"])
        self.assertTrue(verify_ledger([first, second])[0])

    def test_snapshot_mutation_is_detected(self):
        entry = self.first()
        entry["snapshot"]["bias"] = "BEARISH"
        self.assertFalse(verify_ledger([entry])[0])

    def test_record_hash_mutation_is_detected(self):
        entry = self.first()
        entry["record_hash"] = "f" * 64
        self.assertFalse(verify_ledger([entry])[0])

    def test_chain_reordering_is_detected(self):
        first = self.first()
        second = build_ledger_entry(
            sequence=2, event_id="evt-002", occurred_at="2027-01-01T10:15:00+00:00",
            instrument="XAUUSD", state="NO_TRADE", snapshot={},
            previous_hash=first["record_hash"])
        self.assertFalse(verify_ledger([second, first])[0])

    def test_duplicate_event_id_is_rejected(self):
        first = self.first()
        duplicate = build_ledger_entry(
            sequence=2, event_id="evt-001", occurred_at="2027-01-01T10:15:00+00:00",
            instrument="XAUUSD", state="NO_TRADE", snapshot={},
            previous_hash=first["record_hash"])
        self.assertFalse(verify_ledger([first, duplicate])[0])

    def test_actionable_state_is_forbidden(self):
        with self.assertRaises(ValueError):
            build_ledger_entry(
                sequence=1, event_id="evt-003", occurred_at="2027-01-01T10:00:00Z",
                instrument="XAUUSD", state="ACTIONABLE", snapshot={})

    def test_naive_timestamp_is_rejected(self):
        with self.assertRaises(ValueError):
            build_ledger_entry(
                sequence=1, event_id="evt-004", occurred_at="2027-01-01T10:00:00",
                instrument="XAUUSD", state="NO_TRADE", snapshot={})

    def test_non_finite_snapshot_is_rejected(self):
        with self.assertRaises(ValueError):
            build_ledger_entry(
                sequence=1, event_id="evt-005", occurred_at="2027-01-01T10:00:00Z",
                instrument="XAUUSD", state="NO_TRADE", snapshot={"value": float("nan")})

    def test_invalid_sequence_is_rejected(self):
        with self.assertRaises(ValueError):
            build_ledger_entry(
                sequence=True, event_id="evt-006", occurred_at="2027-01-01T10:00:00Z",
                instrument="XAUUSD", state="NO_TRADE", snapshot={})

    def test_unhashable_state_is_rejected(self):
        with self.assertRaises(ValueError):
            build_ledger_entry(
                sequence=1, event_id="evt-007", occurred_at="2027-01-01T10:00:00Z",
                instrument="XAUUSD", state=["NO_TRADE"], snapshot={})

    def test_malformed_state_in_existing_record_fails_closed(self):
        entry = self.first()
        entry["state"] = ["NO_TRADE"]
        self.assertFalse(verify_ledger([entry])[0])

    def test_float_sequence_is_rejected(self):
        with self.assertRaises(ValueError):
            build_ledger_entry(
                sequence=1.0, event_id="evt-008", occurred_at="2027-01-01T10:00:00Z",
                instrument="XAUUSD", state="NO_TRADE", snapshot={})

    def test_empty_ledger_is_valid(self):
        self.assertEqual(verify_ledger([]), (True, ()))

    def test_non_list_ledger_fails_closed(self):
        self.assertFalse(verify_ledger(None)[0])


    def test_oversized_snapshot_is_rejected(self):
        with self.assertRaises(ValueError):
            build_ledger_entry(
                sequence=1, event_id="evt-large", occurred_at="2027-01-01T10:00:00Z",
                instrument="XAUUSD", state="NO_TRADE",
                snapshot={"payload": "x" * (256 * 1024)})

    def test_ledger_record_limit_is_enforced(self):
        with mock.patch("aura_ledger.MAX_LEDGER_RECORDS", 0):
            valid, issues = verify_ledger([self.first()])
        self.assertFalse(valid)
        self.assertIn("record safety limit", issues[0])


if __name__ == "__main__":
    unittest.main()
