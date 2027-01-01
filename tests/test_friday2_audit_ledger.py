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

    def test_unhashed_record_after_hash_chain_begins_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.jsonl"
            append_scan_record(
                path, {"status": "WAIT"},
                {"github_run_id": "808", "github_run_attempt": "1"})
            legacy = build_scan_record({"status": "WAIT", "reason": "legacy inserted"})
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(legacy) + "\\n")
            with self.assertRaisesRegex(ValueError, "unhashed record after hash chain"):
                append_scan_record(
                    path, {"status": "NO_TRADE"},
                    {"github_run_id": "809", "github_run_attempt": "1"})

    def test_legacy_unhashed_record_is_preserved_and_chained_forward(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.jsonl"
            legacy = build_scan_record({"status": "WAIT", "reason": "legacy"})
            path.write_text(json.dumps(legacy) + "\n", encoding="utf-8")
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


    def test_missed_move_audit_measures_market_but_never_claims_fills(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missed.jsonl"
            previous = {
                "scan_time": "2026-12-31T00:02:00+00:00",
                "status": "NO_TRADE",
                "jaal_control_analysis": {
                    "jaal_map": {"last_closed_m5": {
                        "time": "2026-12-30T23:55:00+00:00",
                        "open": 100, "high": 101, "low": 99, "close": 100,
                    }},
                    "entry_evaluation": {"candidates": [
                        {"direction": "BUY", "entry_model": "AGGRESSIVE"}
                    ]},
                },
                "global_risk": {"allow_new_entries": False},
            }
            first = append_scan_record(
                path, previous, {"github_run_id": "901", "github_run_attempt": "1"})
            self.assertEqual(first["status"], "APPENDED")
            current = {
                "scan_time": "2026-12-31T00:17:00+00:00",
                "status": "NO_TRADE",
                "jaal_control_analysis": {
                    "jaal_map": {"recent_m5_window": [
                        {"time": "2026-12-31T00:00:00+00:00", "high": 103, "low": 99, "close": 102},
                        {"time": "2026-12-31T00:05:00+00:00", "high": 105, "low": 101, "close": 104},
                        {"time": "2026-12-31T00:10:00+00:00", "high": 104, "low": 100, "close": 103},
                    ]},
                    "entry_evaluation": {"candidates": []},
                },
            }
            second = append_scan_record(
                path, current, {"github_run_id": "902", "github_run_attempt": "1"})
            self.assertEqual(second["status"], "APPENDED")
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            audit = rows[1]["missed_move_audit"]
            self.assertEqual(audit["root_cause"], "GATE")
            self.assertEqual(audit["market_upside_points"], 5.0)
            self.assertIsNone(audit["captured_points"])
            self.assertFalse(audit["execution_fill_tracking"])
            self.assertFalse(audit["actionable"])

    def test_missed_move_audit_rejects_missing_m5_candle(self):
        previous = {
            "scan_time": "2026-12-31T00:02:00+00:00",
            "jaal_control_analysis": {"jaal_map": {"last_closed_m5": {
                "time": "2026-12-30T23:55:00+00:00", "close": 100,
            }}, "entry_evaluation": {"candidates": []}},
            "global_risk": {"allow_new_entries": False},
        }
        current = {"scan_time": "2026-12-31T00:17:00+00:00",
                   "jaal_control_analysis": {"jaal_map": {"recent_m5_window": [
                       {"time": "2026-12-31T00:00:00+00:00", "high": 103, "low": 99, "close": 102},
                       {"time": "2026-12-31T00:10:00+00:00", "high": 104, "low": 100, "close": 103},
                   ]}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gap.jsonl"
            append_scan_record(path, previous, {"github_run_id": "910"})
            append_scan_record(path, current, {"github_run_id": "911"})
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(rows[-1]["missed_move_audit"]["status"], "UNAVAILABLE")
            self.assertEqual(rows[-1]["missed_move_audit"]["root_cause"],
                             "SCAN_GAP_OR_INSUFFICIENT_CANDLE_WINDOW")

    def test_missed_move_audit_rejects_rolling_window_that_is_too_short(self):
        previous = {
            "scan_time": "2026-12-31T00:02:00+00:00",
            "jaal_control_analysis": {"jaal_map": {"last_closed_m5": {
                "time": "2026-12-30T23:55:00+00:00", "close": 100,
            }}, "entry_evaluation": {"candidates": []}},
            "global_risk": {"allow_new_entries": False},
        }
        current = {"scan_time": "2026-12-31T00:27:00+00:00",
                   "jaal_control_analysis": {"jaal_map": {"recent_m5_window": [
                       {"time": "2026-12-31T00:10:00+00:00", "high": 103, "low": 99, "close": 102},
                       {"time": "2026-12-31T00:15:00+00:00", "high": 104, "low": 100, "close": 103},
                       {"time": "2026-12-31T00:20:00+00:00", "high": 104, "low": 100, "close": 103},
                       {"time": "2026-12-31T00:25:00+00:00", "high": 104, "low": 100, "close": 103},
                   ]}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "short.jsonl"
            append_scan_record(path, previous, {"github_run_id": "912"})
            append_scan_record(path, current, {"github_run_id": "913"})
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(rows[-1]["missed_move_audit"]["status"], "UNAVAILABLE")

    def test_naive_timestamp_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            build_scan_record({"status": "WAIT"}, recorded_at=datetime(2026, 12, 31))

    def test_default_path_uses_utc_date(self):
        value = default_ledger_path(datetime(2026, 12, 31, 23, 30,
                                             tzinfo=timezone.utc))
        self.assertEqual(str(value), ".friday2-ledger/2026-12-31.jsonl")


if __name__ == "__main__":
    unittest.main()
