"""Tests for AURA's bounded caller-driven research batch scanner."""
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

from aura_scanner import scan_research_batch
from aura_ledger_store import load_ledger_file, append_ledger_file, LedgerStoreReport


def cycle(stamp="2027-01-04T10:02:00Z", instrument="XAUUSD"):
    return {
        "findings": [
            {"family": "structure", "direction": "BULLISH", "status": "VERIFIED",
             "evidence": ["closed candle structure"], "source_id": "source-a"},
            {"family": "momentum", "direction": "BULLISH", "status": "VERIFIED",
             "evidence": ["closed candle expansion"], "source_id": "source-b"},
        ],
        "market_data_report": SimpleNamespace(state="VERIFIED"),
        "session_report": SimpleNamespace(state="VERIFIED", is_open=True),
        "news_report": SimpleNamespace(state="VERIFIED", blocked=False),
        "instrument": instrument, "occurred_at": stamp,
        "detector_versions": {"structure": "0.1", "momentum": "0.1"},
        "market_snapshot": {"timeframe": "M15", "price_side": "MID"},
    }


class AURAScannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "aura.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def test_batch_evaluates_multiple_cycles_without_live_claims(self):
        result = scan_research_batch([
            cycle("2027-01-04T10:02:00Z"),
            cycle("2027-01-04T10:17:00Z")])
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(result.processed, 2)
        self.assertEqual(result.rejected, 0)
        self.assertTrue(result.research_only)
        self.assertFalse(result.actionable)
        self.assertTrue(all(x.state == "RESEARCH_CANDIDATE" for x in result.items))

    def test_batch_writes_each_cycle_to_hash_chained_ledger(self):
        result = scan_research_batch([
            cycle("2027-01-04T10:02:00Z"),
            cycle("2027-01-04T10:17:00Z")], ledger_path=self.path)
        self.assertEqual(result.processed, 2)
        self.assertEqual(result.ledger_state, "VERIFIED")
        stored = load_ledger_file(self.path)
        self.assertEqual(stored.state, "VERIFIED")
        self.assertEqual(len(stored.entries), 2)

    def test_duplicate_cycle_identity_is_rejected_before_second_write(self):
        item = cycle()
        result = scan_research_batch([item, item], ledger_path=self.path)
        self.assertEqual(result.state, "PARTIAL")
        self.assertEqual(result.processed, 1)
        self.assertEqual(result.rejected, 1)
        self.assertEqual(len(load_ledger_file(self.path).entries), 1)

    def test_equivalent_timezone_instants_are_duplicate_within_batch(self):
        first = cycle("2027-01-04T10:02:00Z")
        second = cycle("2027-01-04T11:02:00+01:00")
        result = scan_research_batch([first, second], ledger_path=self.path)
        self.assertEqual(result.processed, 1)
        self.assertEqual(result.rejected, 1)
        self.assertEqual(len(load_ledger_file(self.path).entries), 1)

    def test_equivalent_timezone_instant_matches_existing_ledger(self):
        scan_research_batch([cycle("2027-01-04T10:02:00Z")], ledger_path=self.path)
        result = scan_research_batch(
            [cycle("2027-01-04T11:02:00+01:00")], ledger_path=self.path)
        self.assertEqual(result.processed, 0)
        self.assertEqual(result.rejected, 1)
        self.assertEqual(result.ledger_state, "NOT_WRITTEN")

    def test_existing_ledger_duplicate_is_rejected(self):
        scan_research_batch([cycle()], ledger_path=self.path)
        result = scan_research_batch([cycle()], ledger_path=self.path)
        self.assertEqual(result.processed, 0)
        self.assertEqual(result.items[0].state, "UNAVAILABLE")
        self.assertEqual(result.ledger_state, "NOT_WRITTEN")

    def test_corrupt_existing_ledger_refuses_entire_batch(self):
        self.path.write_text("{broken}\n", encoding="utf-8")
        result = scan_research_batch([cycle()], ledger_path=self.path)
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertEqual(result.processed, 0)
        self.assertEqual(result.ledger_state, "UNAVAILABLE")

    def test_malformed_cycle_does_not_stop_later_valid_cycle(self):
        result = scan_research_batch([{"instrument": "XAUUSD"}, cycle()])
        self.assertEqual(result.state, "PARTIAL")
        self.assertEqual(result.processed, 1)
        self.assertEqual(result.rejected, 1)

    def test_invalid_timestamp_fails_closed(self):
        item = cycle(stamp="not-a-timestamp")
        result = scan_research_batch([item])
        self.assertEqual(result.items[0].state, "UNAVAILABLE")
        self.assertEqual(result.processed, 0)

    def test_partial_batch_write_can_resume_without_duplicate_records(self):
        first_cycle = cycle("2027-01-04T10:02:00Z")
        second_cycle = cycle("2027-01-04T10:17:00Z")
        original_append = append_ledger_file
        calls = {"count": 0}

        def fail_second_append(*args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                return original_append(*args, **kwargs)
            return LedgerStoreReport(
                "UNAVAILABLE", (), ("Simulated write interruption.",), durable=False)

        with patch("aura_research_recorder.append_ledger_file",
                   side_effect=fail_second_append):
            interrupted = scan_research_batch(
                [first_cycle, second_cycle], ledger_path=self.path)
        self.assertEqual(interrupted.state, "PARTIAL")
        self.assertEqual(interrupted.processed, 2)
        self.assertEqual(interrupted.ledger_state, "UNAVAILABLE")
        self.assertEqual(len(load_ledger_file(self.path).entries), 1)

        resumed = scan_research_batch(
            [first_cycle, second_cycle], ledger_path=self.path)
        self.assertEqual(resumed.state, "PARTIAL")
        self.assertEqual(resumed.processed, 1)
        self.assertEqual(resumed.rejected, 1)
        self.assertEqual(resumed.ledger_state, "VERIFIED")
        entries = load_ledger_file(self.path).entries
        self.assertEqual(len(entries), 2)
        self.assertEqual(
            [entry["occurred_at"] for entry in entries],
            ["2027-01-04T10:02:00Z", "2027-01-04T10:17:00Z"])

    def test_batch_reports_degraded_ledger_durability(self):
        report = SimpleNamespace(
            verdict=SimpleNamespace(state="RESEARCH_CANDIDATE"),
            ledger_state="VERIFIED", ledger_durable=False)
        with patch("aura_scanner.evaluate_research_cycle", return_value=report):
            result = scan_research_batch([cycle()], ledger_path=self.path)
        self.assertEqual(result.processed, 1)
        self.assertEqual(result.ledger_state, "DURABILITY_DEGRADED")

    def test_timestamp_that_overflows_utc_normalization_fails_closed(self):
        item = cycle(stamp="0001-01-01T00:00:00+14:00")
        result = scan_research_batch([item, cycle("2027-01-04T10:17:00Z")])
        self.assertEqual(result.state, "PARTIAL")
        self.assertEqual(result.items[0].state, "UNAVAILABLE")
        self.assertEqual(result.processed, 1)
        self.assertEqual(result.rejected, 1)

    def test_unbounded_or_non_list_input_is_rejected(self):
        self.assertEqual(scan_research_batch(iter([cycle()])).state, "UNAVAILABLE")
        self.assertEqual(scan_research_batch([cycle()], max_cycles=0).state, "UNAVAILABLE")
        self.assertEqual(scan_research_batch([cycle(), cycle()], max_cycles=1).state,
                         "UNAVAILABLE")

    def test_invalid_independence_threshold_is_rejected(self):
        self.assertEqual(scan_research_batch([cycle()], min_independent_families=1).state,
                         "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
