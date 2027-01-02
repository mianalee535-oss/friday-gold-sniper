"""Tests for atomic batch recording of AURA replay observations."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from aura_replay import replay_candles
from aura_replay_recorder import record_replay_observations
from aura_ledger_store import load_ledger_file


def replay_report(n=35):
    from datetime import datetime, timedelta, timezone
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    bars = []
    for i in range(n):
        opened = start + timedelta(minutes=15 * i)
        closed = opened + timedelta(minutes=15)
        bars.append({
            "open_time": opened.isoformat(), "close_time": closed.isoformat(),
            "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        })
    return replay_candles(
        bars, instrument="XAUUSD", interval="M15", price_side="MID",
        data_source_id="source-2027")


class AURAReplayRecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "replay.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def record(self, report=None):
        return record_replay_observations(
            self.path, report or replay_report(),
            detector_versions={"structure": "0.1", "momentum": "0.1"},
            market_snapshot={"price_side": "MID", "interval": "M15"})

    def test_replay_observations_are_recorded_as_one_batch(self):
        result = self.record()
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(len(result.entries), 5)
        self.assertEqual(load_ledger_file(self.path).state, "VERIFIED")

    def test_each_record_preserves_research_only_verdict(self):
        self.record()
        records = load_ledger_file(self.path).entries
        self.assertTrue(all(x["snapshot"]["verdict"]["research_only"] for x in records))
        self.assertTrue(all(not x["snapshot"]["verdict"]["actionable"] for x in records))

    def test_repeated_replay_is_refused_without_partial_append(self):
        first = self.record()
        second = self.record()
        self.assertEqual(second.state, "UNAVAILABLE")
        self.assertEqual(load_ledger_file(self.path).entries, first.entries)

    def test_unavailable_replay_is_refused(self):
        report = SimpleNamespace(
            state="UNAVAILABLE", research_only=True, actionable=False,
            instrument="XAUUSD", data_source_id="src", observations=())
        self.assertEqual(self.record(report).state, "UNAVAILABLE")

    def test_actionable_replay_is_refused(self):
        report = SimpleNamespace(
            state="VERIFIED", research_only=True, actionable=True,
            instrument="XAUUSD", data_source_id="src", observations=())
        self.assertEqual(self.record(report).state, "UNAVAILABLE")

    def test_bad_detector_versions_are_refused(self):
        result = record_replay_observations(
            self.path, replay_report(), detector_versions={"v": float("nan")},
            market_snapshot={})
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_bad_market_snapshot_is_refused_atomically(self):
        result = record_replay_observations(
            self.path, replay_report(), detector_versions={},
            market_snapshot={"v": float("nan")})
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertFalse(self.path.exists())

    def test_unhashable_verdict_state_is_refused(self):
        verdict = SimpleNamespace(
            state=["NO_TRADE"], bias="UNRESOLVED", supporting_families=(),
            opposing_families=(), unavailable_families=(), reasons=(),
            research_only=True, actionable=False)
        observation = SimpleNamespace(
            index=30, close_time="2027-01-01T07:45:00Z", close=100.0,
            trend="RANGE_OR_MIXED", volatility="NORMAL", structure_event=None,
            momentum_direction=None, research_only=True, verdict=verdict)
        report = SimpleNamespace(
            state="VERIFIED", research_only=True, actionable=False,
            instrument="XAUUSD", data_source_id="source-2027",
            observations=(observation,))
        self.assertEqual(self.record(report).state, "UNAVAILABLE")

    def test_malformed_observation_is_refused(self):
        report = replay_report()
        malformed = SimpleNamespace(
            index=0, close_time="2027-01-01T00:00:00Z", close=100,
            trend="RANGE", volatility="NORMAL", structure_event=None,
            momentum_direction=None, research_only=False, verdict=None)
        bad_report = SimpleNamespace(
            state="VERIFIED", research_only=True, actionable=False,
            instrument="XAUUSD", data_source_id="src", observations=(malformed,))
        self.assertEqual(self.record(bad_report).state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
