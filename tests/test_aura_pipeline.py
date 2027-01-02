"""Tests for AURA's caller-driven end-to-end research pipeline."""
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

from aura_pipeline import evaluate_research_cycle
from aura_ledger_store import load_ledger_file


def finding(family, source, direction="BULLISH"):
    return {"family": family, "direction": direction, "status": "VERIFIED",
            "evidence": ["validated historical observation"], "source_id": source}


def reports(session_open=True, news_blocked=False, market_state="VERIFIED"):
    return (
        SimpleNamespace(state=market_state),
        SimpleNamespace(state="VERIFIED", is_open=session_open),
        SimpleNamespace(state="VERIFIED", blocked=news_blocked),
    )


class AURAPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "aura.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def run_cycle(self, findings=None, session_open=True, news_blocked=False,
                  market_state="VERIFIED", ledger_path=None):
        market, session, news = reports(session_open, news_blocked, market_state)
        return evaluate_research_cycle(
            findings=findings if findings is not None else [
                finding("structure", "origin-a"), finding("momentum", "origin-b")],
            market_data_report=market, session_report=session, news_report=news,
            instrument="XAUUSD", occurred_at="2027-01-04T10:02:00Z",
            detector_versions={"structure": "0.1", "momentum": "0.1"},
            market_snapshot={"timeframe": "M15", "price_side": "MID"},
            ledger_path=ledger_path)

    def test_verified_snapshot_produces_research_candidate_only(self):
        result = self.run_cycle()
        self.assertEqual(result.verdict.state, "RESEARCH_CANDIDATE")
        self.assertTrue(result.research_only)
        self.assertFalse(result.actionable)
        self.assertEqual(dict(result.gates)["execution"], "UNAVAILABLE")

    def test_closed_session_is_visible_and_never_actionable(self):
        result = self.run_cycle(session_open=False)
        self.assertEqual(dict(result.gates)["session"], "BLOCKED")
        self.assertFalse(result.actionable)
        self.assertTrue(any("session=BLOCKED" in x for x in result.verdict.reasons))

    def test_news_blackout_is_visible_and_never_actionable(self):
        result = self.run_cycle(news_blocked=True)
        self.assertEqual(dict(result.gates)["news"], "BLOCKED")
        self.assertFalse(result.actionable)

    def test_missing_market_data_gate_is_unavailable(self):
        result = self.run_cycle(market_state="UNAVAILABLE")
        self.assertEqual(dict(result.gates)["market_data"], "UNAVAILABLE")
        self.assertFalse(result.actionable)

    def test_conflicting_detector_evidence_remains_conflict(self):
        result = self.run_cycle(findings=[
            finding("structure", "origin-a", "BULLISH"),
            finding("momentum", "origin-b", "BEARISH")])
        self.assertEqual(result.verdict.state, "CONFLICT")

    def test_same_evidence_origin_cannot_confirm_candidate(self):
        result = self.run_cycle(findings=[
            finding("structure", "shared-origin"),
            finding("momentum", "shared-origin")])
        self.assertEqual(result.verdict.state, "NO_TRADE")

    def test_optional_ledger_records_pipeline_verdict(self):
        result = self.run_cycle(ledger_path=self.path)
        self.assertEqual(result.ledger_state, "VERIFIED")
        records = load_ledger_file(self.path)
        self.assertEqual(len(records.entries), 1)
        self.assertFalse(records.entries[0]["snapshot"]["verdict"]["actionable"])

    def test_pipeline_does_not_claim_recording_without_path(self):
        result = self.run_cycle()
        self.assertEqual(result.ledger_state, "NOT_CONFIGURED")
        self.assertFalse(self.path.exists())

    def test_malformed_finding_is_recorded_as_unavailable(self):
        result = self.run_cycle(findings=[{"family": "broken"}], ledger_path=self.path)
        self.assertEqual(result.verdict.state, "UNAVAILABLE")
        self.assertEqual(result.ledger_state, "VERIFIED")

    def test_directory_fsync_failure_is_exposed_as_degraded_durability(self):
        market, session, news = reports()
        stored = SimpleNamespace(
            state="VERIFIED",
            issues=("Parent-directory fsync unavailable.",),
            durable=False)
        with patch("aura_pipeline.record_research_verdict", return_value=stored):
            result = evaluate_research_cycle(
                findings=[finding("structure", "origin-a")],
                market_data_report=market, session_report=session, news_report=news,
                instrument="XAUUSD", occurred_at="2027-01-04T10:02:00Z",
                detector_versions={"structure": "0.1"},
                market_snapshot={"timeframe": "M15"}, ledger_path=self.path)
        self.assertEqual(result.ledger_state, "VERIFIED")
        self.assertFalse(result.ledger_durable)
        self.assertTrue(result.ledger_issues)


    def test_invalid_cycle_timestamp_is_unavailable_without_ledger(self):
        market, session, news = reports()
        result = evaluate_research_cycle(
            findings=[finding("structure", "origin-a")],
            market_data_report=market, session_report=session, news_report=news,
            instrument="XAUUSD", occurred_at="not-a-timestamp",
            detector_versions={"structure": "0.1"},
            market_snapshot={"timeframe": "M15"})
        self.assertEqual(result.verdict.state, "UNAVAILABLE")
        self.assertEqual(result.ledger_state, "NOT_ATTEMPTED")
        self.assertFalse(result.actionable)

    def test_bad_snapshot_causes_ledger_failure_but_preserves_verdict(self):
        market, session, news = reports()
        result = evaluate_research_cycle(
            findings=[finding("structure", "origin-a")],
            market_data_report=market, session_report=session, news_report=news,
            instrument="XAUUSD", occurred_at="2027-01-04T10:02:00Z",
            detector_versions={"structure": "0.1"},
            market_snapshot={"bad": float("nan")}, ledger_path=self.path)
        self.assertEqual(result.verdict.state, "NO_TRADE")
        self.assertEqual(result.ledger_state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
