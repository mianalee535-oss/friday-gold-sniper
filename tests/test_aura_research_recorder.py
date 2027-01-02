"""Tests for recording AURA reasoning verdicts in the durable ledger."""
import tempfile
from collections.abc import Mapping
import unittest
from pathlib import Path
from types import SimpleNamespace

from aura_reasoning import reason_over_market
from aura_research_recorder import record_research_verdict
from aura_ledger_store import load_ledger_file


def finding(family, source):
    return {"family": family, "direction": "BULLISH", "status": "VERIFIED",
            "evidence": ["closed-bar observation"], "source_id": source}


class AURAResearchRecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "research.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def record(self, verdict):
        return record_research_verdict(
            self.path, verdict, event_id="verdict-1",
            occurred_at="2027-01-01T11:00:00Z", instrument="XAUUSD",
            detector_versions={"momentum": "0.1", "structure": "0.1"},
            market_snapshot={"timeframe": "M15", "price_side": "MID"})

    def test_research_candidate_is_recorded_with_explanation(self):
        verdict = reason_over_market(
            [finding("structure", "source-a"), finding("momentum", "source-b")], {})
        result = self.record(verdict)
        self.assertEqual(result.state, "VERIFIED")
        stored = load_ledger_file(self.path).entries[0]
        self.assertEqual(stored["state"], "RESEARCH_CANDIDATE")
        self.assertFalse(stored["snapshot"]["verdict"]["actionable"])
        self.assertEqual(stored["snapshot"]["market_snapshot"]["timeframe"], "M15")

    def test_no_trade_verdict_is_also_recordable(self):
        verdict = reason_over_market([], {})
        self.assertEqual(self.record(verdict).state, "VERIFIED")

    def test_actionable_verdict_is_refused(self):
        verdict = SimpleNamespace(
            research_only=False, actionable=True, state="ACTIONABLE", bias="BULLISH",
            supporting_families=(), opposing_families=(), unavailable_families=(),
            reasons=())
        self.assertEqual(self.record(verdict).state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_missing_research_only_flag_is_refused(self):
        verdict = SimpleNamespace(state="NO_TRADE", bias="UNRESOLVED",
            supporting_families=(), opposing_families=(), unavailable_families=(),
            reasons=(), actionable=False)
        self.assertEqual(self.record(verdict).state, "UNAVAILABLE")

    def test_malformed_explanation_is_refused(self):
        verdict = SimpleNamespace(
            research_only=True, actionable=False, state="NO_TRADE", bias="UNRESOLVED",
            supporting_families="not-a-list", opposing_families=(),
            unavailable_families=(), reasons=())
        self.assertEqual(self.record(verdict).state, "UNAVAILABLE")

    def test_bad_provenance_is_refused(self):
        verdict = reason_over_market([], {})
        result = record_research_verdict(
            self.path, verdict, event_id="v2", occurred_at="2027-01-01T11:00:00Z",
            instrument="XAUUSD", detector_versions=[], market_snapshot={})
        self.assertEqual(result.state, "UNAVAILABLE")


    def test_broken_verdict_property_fails_closed(self):
        class BrokenVerdict:
            @property
            def research_only(self):
                raise RuntimeError("property unavailable")
        result = self.record(BrokenVerdict())
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_broken_provenance_mapping_fails_closed(self):
        class BrokenMapping(Mapping):
            def __iter__(self):
                raise RuntimeError("mapping unavailable")
            def __len__(self):
                return 1
            def __getitem__(self, key):
                raise RuntimeError("mapping unavailable")
        verdict = reason_over_market([], {})
        result = record_research_verdict(
            self.path, verdict, event_id="v3",
            occurred_at="2027-01-01T11:00:00Z", instrument="XAUUSD",
            detector_versions=BrokenMapping(), market_snapshot={})
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
