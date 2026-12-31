"""Tests for append-only research scan ledger."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from friday2_audit_ledger import append_scan_record, build_scan_record, default_ledger_path


class AuditLedgerTests(unittest.TestCase):
    def test_record_preserves_blocked_candidate_and_no_trade_reason(self):
        result = {
            "status": "NO_TRADE",
            "reason": "GLOBAL_RISK: session unavailable",
            "global_risk": {"status": "UNAVAILABLE", "allow_new_entries": False,
                            "reason": "session unavailable"},
            "economic_news": {"status": "CLEAR"},
            "plan_a_analysis": {"status": "NO_TRADE", "reason": "GLOBAL_RISK",
                                "signal_id": "aaaaaaaaaaaaaaaa",
                                "signal": {"direction": "BUY", "entry": 2000}},
            "plan_b_analysis": {"status": "WAIT", "reason": "no setup"},
        }
        record = build_scan_record(
            result, {"github_run_id": "123", "github_run_attempt": "2"},
            datetime(2026, 12, 31, tzinfo=timezone.utc),
        )
        self.assertEqual(record["classification"], "RESEARCH_ONLY")
        self.assertFalse(record["actionable"])
        self.assertEqual(record["decision_status"], "NO_TRADE")
        self.assertEqual(record["candidates"][1]["signal"]["entry"], 2000)
        self.assertEqual(record["candidates"][1]["reason"], "GLOBAL_RISK")
        self.assertEqual(record["scan"]["reason"], result["reason"])
        self.assertEqual(record["scan_id"], "github:123:2")

    def test_append_is_durable_jsonl_and_idempotent_by_workflow_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "2026-12-31.jsonl"
            result = {"status": "WAIT", "reason": "No setup"}
            metadata = {"github_run_id": "456", "github_run_attempt": "1"}
            first = append_scan_record(path, result, metadata)
            second = append_scan_record(path, result, metadata)
            self.assertEqual(first["status"], "APPENDED")
            self.assertEqual(second["status"], "DUPLICATE")
            rows = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(rows), 1)
            saved = json.loads(rows[0])
            self.assertEqual(saved["decision_status"], "WAIT")
            self.assertRegex(saved["record_hash"], r"^[0-9a-f]{64}$")
            self.assertIsNone(saved["previous_record_hash"])
            third = append_scan_record(
                path, {"status": "NO_TRADE"},
                {"github_run_id": "457", "github_run_attempt": "1"})
            self.assertEqual(third["status"], "APPENDED")
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[1]["previous_record_hash"], rows[0]["record_hash"])

    def test_corrupt_existing_ledger_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.jsonl"
            path.write_text("{broken\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "corrupt JSONL"):
                append_scan_record(path, {"status": "NO_TRADE"})

    def test_tampered_hashed_record_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tampered.jsonl"
            append_scan_record(path, {"status": "WAIT", "reason": "original"},
                               {"github_run_id": "789", "github_run_attempt": "1"})
            saved = json.loads(path.read_text(encoding="utf-8"))
            saved["scan"]["reason"] = "tampered"
            path.write_text(json.dumps(saved) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "integrity check failed"):
                append_scan_record(path, {"status": "NO_TRADE"},
                                   {"github_run_id": "790", "github_run_attempt": "1"})

    def test_deleted_middle_record_breaks_hash_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chain.jsonl"
            append_scan_record(path, {"status": "WAIT"},
                               {"github_run_id": "801", "github_run_attempt": "1"})
            append_scan_record(path, {"status": "WAIT"},
                               {"github_run_id": "802", "github_run_attempt": "1"})
            append_scan_record(path, {"status": "WAIT"},
                               {"github_run_id": "803", "github_run_attempt": "1"})
            rows = path.read_text(encoding="utf-8").splitlines()
            path.write_text(rows[0] + "\n" + rows[2] + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "integrity check failed"):
                append_scan_record(path, {"status": "NO_TRADE"},
                                   {"github_run_id": "804", "github_run_attempt": "1"})

    def test_legacy_unhashed_record_is_preserved_and_chained_forward(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.jsonl"
            legacy = build_scan_record({"status": "WAIT", "reason": "legacy"})
            path.write_text(json.dumps(legacy) + "\\n", encoding="utf-8")
            result = append_scan_record(
                path, {"status": "NO_TRADE"},
                {"github_run_id": "805", "github_run_attempt": "1"})
            self.assertEqual(result["status"], "APPENDED")
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertNotIn("record_hash", rows[0])
            self.assertIsNone(rows[1]["previous_record_hash"])

    def test_truncated_tail_fails_closed_without_silent_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "interrupted.jsonl"
            append_scan_record(path, {"status": "WAIT"},
                               {"github_run_id": "806", "github_run_attempt": "1"})
            original = path.read_bytes()
            path.write_bytes(original + b'{"schema_version":')
            with self.assertRaisesRegex(ValueError, "corrupt JSONL"):
                append_scan_record(path, {"status": "NO_TRADE"},
                                   {"github_run_id": "807", "github_run_attempt": "1"})
            self.assertEqual(path.read_bytes(), original + b'{"schema_version":')

    def test_naive_timestamp_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            build_scan_record({"status": "WAIT"}, recorded_at=datetime(2026, 12, 31))

    def test_default_path_uses_utc_date(self):
        value = default_ledger_path(datetime(2026, 12, 31, 23, 30,
                                             tzinfo=timezone.utc))
        self.assertEqual(str(value), ".friday2-ledger/2026-12-31.jsonl")


if __name__ == "__main__":
    unittest.main()
