"""Tests for AURA's atomic JSONL research-ledger storage."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aura_ledger_store import append_ledger_file, append_ledger_batch, load_ledger_file, MAX_LEDGER_BYTES, MAX_LEDGER_RECORDS


class AURALedgerStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "nested" / "aura-ledger.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def append(self, event_id="event-1", state="NO_TRADE"):
        return append_ledger_file(
            self.path, event_id=event_id, occurred_at="2027-01-01T10:00:00Z",
            instrument="XAUUSD", state=state, snapshot={"source": "test"})

    def test_missing_file_loads_as_empty_valid_ledger(self):
        result = load_ledger_file(self.path)
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.entries, ())

    def test_append_creates_parent_and_durable_jsonl(self):
        result = self.append()
        self.assertEqual(result.state, "VERIFIED")
        self.assertTrue(self.path.is_file())
        self.assertEqual(load_ledger_file(self.path).entries, result.entries)
        self.assertIsInstance(result.durable, bool)

    def test_directory_fsync_failure_downgrades_durability_not_integrity(self):
        with patch("aura_ledger_store.os.fsync",
                   side_effect=[None, OSError("directory sync unavailable")]):
            result = self.append()
        self.assertEqual(result.state, "VERIFIED")
        self.assertFalse(result.durable)
        self.assertTrue(result.issues)
        self.assertEqual(load_ledger_file(self.path).state, "VERIFIED")

    def test_directory_close_failure_downgrades_durability_not_integrity(self):
        with patch("aura_ledger_store.os.close",
                   side_effect=OSError("directory close unavailable")):
            result = self.append()
        self.assertEqual(result.state, "VERIFIED")
        self.assertFalse(result.durable)
        self.assertTrue(result.issues)
        self.assertEqual(load_ledger_file(self.path).state, "VERIFIED")

    def test_multiple_appends_form_valid_hash_chain(self):
        self.append("event-1")
        second = append_ledger_file(
            self.path, event_id="event-2", occurred_at="2027-01-01T10:15:00Z",
            instrument="XAUUSD", state="RESEARCH_CANDIDATE", snapshot={"bias": "BEARISH"})
        self.assertEqual(second.state, "VERIFIED")
        self.assertEqual(len(load_ledger_file(self.path).entries), 2)

    def test_duplicate_event_id_is_refused_without_overwrite(self):
        first = self.append("event-1")
        second = self.append("event-1")
        self.assertEqual(second.state, "UNAVAILABLE")
        self.assertEqual(load_ledger_file(self.path).entries, first.entries)

    def test_invalid_new_state_is_refused(self):
        result = self.append(state="ACTIONABLE")
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_corrupted_existing_file_blocks_append(self):
        self.append()
        original = self.path.read_text(encoding="utf-8")
        self.path.write_text(original.replace("NO_TRADE", "CONFLICT"), encoding="utf-8")
        result = self.append("event-2")
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertNotIn("event-2", self.path.read_text(encoding="utf-8"))

    def test_malformed_json_fails_closed(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{broken}\n", encoding="utf-8")
        self.assertEqual(load_ledger_file(self.path).state, "UNAVAILABLE")

    def test_blank_line_fails_closed(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("\n", encoding="utf-8")
        self.assertEqual(load_ledger_file(self.path).state, "UNAVAILABLE")

    def test_non_object_json_fails_closed(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps(["not", "a", "record"]) + "\n", encoding="utf-8")
        self.assertEqual(load_ledger_file(self.path).state, "UNAVAILABLE")

    def test_naive_timestamp_is_refused(self):
        result = append_ledger_file(
            self.path, event_id="event-1", occurred_at="2027-01-01T10:00:00",
            instrument="XAUUSD", state="NO_TRADE", snapshot={})
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_tampered_record_is_not_silently_repaired(self):
        self.append()
        records = [json.loads(x) for x in self.path.read_text().splitlines()]
        records[0]["snapshot"]["source"] = "tampered"
        self.path.write_text(json.dumps(records[0]) + "\n", encoding="utf-8")
        result = append_ledger_file(
            self.path, event_id="event-2", occurred_at="2027-01-01T10:15:00Z",
            instrument="XAUUSD", state="NO_TRADE", snapshot={})
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertEqual(len(load_ledger_file(self.path).entries), 1)

    def test_batch_append_creates_contiguous_chain(self):
        result = append_ledger_batch(self.path, [
            {"event_id": "batch-1", "occurred_at": "2027-01-01T10:00:00Z",
             "instrument": "XAUUSD", "state": "NO_TRADE", "snapshot": {"n": 1}},
            {"event_id": "batch-2", "occurred_at": "2027-01-01T10:15:00Z",
             "instrument": "XAUUSD", "state": "CONFLICT", "snapshot": {"n": 2}},
        ])
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual([x["sequence"] for x in result.entries], [1, 2])

    def test_invalid_batch_record_refuses_entire_batch(self):
        result = append_ledger_batch(self.path, [
            {"event_id": "batch-1", "occurred_at": "2027-01-01T10:00:00Z",
             "instrument": "XAUUSD", "state": "NO_TRADE", "snapshot": {}},
            {"event_id": "batch-2", "occurred_at": "2027-01-01T10:15:00Z",
             "instrument": "XAUUSD", "state": "ACTIONABLE", "snapshot": {}},
        ])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_duplicate_ids_inside_batch_refuse_entire_batch(self):
        result = append_ledger_batch(self.path, [
            {"event_id": "same", "occurred_at": "2027-01-01T10:00:00Z",
             "instrument": "XAUUSD", "state": "NO_TRADE", "snapshot": {}},
            {"event_id": "same", "occurred_at": "2027-01-01T10:15:00Z",
             "instrument": "XAUUSD", "state": "NO_TRADE", "snapshot": {}},
        ])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_empty_batch_does_not_create_file(self):
        result = append_ledger_batch(self.path, [])
        self.assertEqual(result.state, "VERIFIED")
        self.assertFalse(self.path.exists())

    def test_non_list_batch_fails_closed(self):
        self.assertEqual(append_ledger_batch(self.path, None).state, "UNAVAILABLE")

    def test_replace_failure_preserves_previous_ledger_and_cleans_temp_file(self):
        first = self.append("event-1")
        original = self.path.read_bytes()
        with patch("aura_ledger_store.os.replace",
                   side_effect=OSError("simulated atomic replace failure")):
            failed = append_ledger_file(
                self.path, event_id="event-2", occurred_at="2027-01-01T10:15:00Z",
                instrument="XAUUSD", state="NO_TRADE", snapshot={"source": "retry"})
        self.assertEqual(failed.state, "UNAVAILABLE")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(load_ledger_file(self.path).entries, first.entries)
        self.assertEqual(list(self.path.parent.glob(".aura-ledger.jsonl.*.tmp")), [])

    def test_retry_after_replace_failure_commits_once(self):
        self.append("event-1")
        with patch("aura_ledger_store.os.replace",
                   side_effect=OSError("simulated replace failure")):
            failed = append_ledger_file(
                self.path, event_id="event-2", occurred_at="2027-01-01T10:15:00Z",
                instrument="XAUUSD", state="NO_TRADE", snapshot={})
        self.assertEqual(failed.state, "UNAVAILABLE")
        retried = append_ledger_file(
            self.path, event_id="event-2", occurred_at="2027-01-01T10:15:00Z",
            instrument="XAUUSD", state="NO_TRADE", snapshot={})
        self.assertEqual(retried.state, "VERIFIED")
        self.assertEqual([x["event_id"] for x in retried.entries],
                         ["event-1", "event-2"])

    def test_orphaned_temp_file_does_not_block_verified_recovery(self):
        self.path.parent.mkdir(parents=True)
        orphan = self.path.parent / ".aura-ledger.jsonl.abandoned.tmp"
        orphan.write_text('{"incomplete": true}', encoding="utf-8")
        result = self.append("event-after-restart")
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(len(load_ledger_file(self.path).entries), 1)
        self.assertTrue(orphan.exists())

    def test_failed_append_does_not_change_existing_valid_file(self):
        first = self.append()
        result = self.append("event-2", state="ACTIONABLE")
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertEqual(load_ledger_file(self.path).entries, first.entries)


    def test_oversized_file_is_rejected(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b" " * (MAX_LEDGER_BYTES + 1))
        result = load_ledger_file(self.path)
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertIn("byte safety limit", result.issues[0])

    def test_record_count_limit_is_enforced_during_load(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{}\n" * (MAX_LEDGER_RECORDS + 1), encoding="utf-8")
        result = load_ledger_file(self.path)
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertIn("record safety limit", result.issues[0])

    def test_oversized_snapshot_is_rejected_without_file_creation(self):
        result = append_ledger_file(
            self.path, event_id="large", occurred_at="2027-01-01T10:00:00Z",
            instrument="XAUUSD", state="NO_TRADE",
            snapshot={"payload": "x" * (256 * 1024)})
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_append_record_limit_preserves_existing_ledger(self):
        with patch("aura_ledger_store.MAX_LEDGER_RECORDS", 1):
            first = self.append("event-1")
            second = append_ledger_file(
                self.path, event_id="event-2", occurred_at="2027-01-01T10:15:00Z",
                instrument="XAUUSD", state="NO_TRADE", snapshot={})
        self.assertEqual(first.state, "VERIFIED")
        self.assertEqual(second.state, "UNAVAILABLE")
        self.assertEqual(load_ledger_file(self.path).entries, first.entries)

    def test_deeply_nested_json_fails_closed(self):
        self.path.parent.mkdir(parents=True)
        nested = "{" + '"x":' * 1100 + "0" + "}" * 1100
        self.path.write_text(nested + "\n", encoding="utf-8")
        result = load_ledger_file(self.path)
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertIn("excessively nested", result.issues[0])
    def test_hostile_snapshot_mapping_fails_closed_without_raising(self):
        from collections.abc import Mapping
        class BrokenMapping(Mapping):
            def __iter__(self):
                raise RuntimeError("cannot enumerate")
            def __len__(self):
                return 1
            def __getitem__(self, key):
                raise RuntimeError("cannot read")
        result = append_ledger_file(
            self.path, event_id="hostile", occurred_at="2027-01-01T10:00:00Z",
            instrument="XAUUSD", state="NO_TRADE", snapshot=BrokenMapping())
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_hostile_batch_mapping_fails_closed_without_raising(self):
        from collections.abc import Mapping
        class BrokenMapping(Mapping):
            def __iter__(self):
                raise RuntimeError("cannot enumerate")
            def __len__(self):
                return 1
            def __getitem__(self, key):
                raise RuntimeError("cannot read")
        result = append_ledger_batch(self.path, [BrokenMapping()])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())
    def test_batch_total_byte_limit_is_enforced_incrementally(self):
        with patch("aura_ledger_store.MAX_LEDGER_BYTES", 1200):
            result = append_ledger_batch(self.path, [
                {"event_id": "large-1", "occurred_at": "2027-01-01T10:00:00Z",
                 "instrument": "XAUUSD", "state": "NO_TRADE", "snapshot": {"data": "a" * 700}},
                {"event_id": "large-2", "occurred_at": "2027-01-01T10:15:00Z",
                 "instrument": "XAUUSD", "state": "NO_TRADE", "snapshot": {"data": "b" * 700}},
            ])
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

if __name__ == "__main__":
    unittest.main()
