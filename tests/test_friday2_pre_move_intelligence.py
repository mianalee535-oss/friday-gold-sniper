"""Tests for causal two-sided pre-move pressure diagnostics."""
import unittest
from datetime import datetime, timedelta, timezone
from friday2_core import Candle
from friday2_pre_move_intelligence import read_pre_move_pressure
TZ = timezone.utc

def build(rows):
    start = datetime(2026, 12, 1, tzinfo=TZ)
    return [Candle((start + timedelta(minutes=5*i)).isoformat(), *row)
            for i, row in enumerate(rows)]

class PreMovePressureTests(unittest.TestCase):
    def test_insufficient_history_fails_closed(self):
        self.assertEqual(read_pre_move_pressure(build([(100,101,99,100)]*10))["status"], "UNAVAILABLE")
    def test_bullish_pressure(self):
        rows = [(100,101,99,100)]*24 + [(100+i*.1,101+i*.1,99+i*.1,100.8+i*.1) for i in range(12)]
        out = read_pre_move_pressure(build(rows))
        self.assertEqual(out["bias"], "BULLISH_PRESSURE")
        self.assertGreater(out["bullish_evidence_score"], out["bearish_evidence_score"])
        self.assertAlmostEqual(out["bullish_evidence_score"] + out["bearish_evidence_score"], 100.0)
    def test_bearish_pressure_is_symmetric(self):
        rows = [(100,101,99,100)]*24 + [(100-i*.1,101-i*.1,99-i*.1,99.2-i*.1) for i in range(12)]
        out = read_pre_move_pressure(build(rows))
        self.assertEqual(out["bias"], "BEARISH_PRESSURE")
        self.assertGreater(out["bearish_evidence_score"], out["bullish_evidence_score"])
    def test_compression_without_directional_claim(self):
        rows = [(100,102,98,100)]*24 + [(100,100.3,99.7,100)]*12
        out = read_pre_move_pressure(build(rows))
        self.assertEqual(out["state"], "COMPRESSION")
        self.assertEqual(out["bias"], "BALANCED")
    def test_future_append_does_not_change_prior_snapshot(self):
        rows = [(100,101,99,100)]*24 + [(100+i*.1,101+i*.1,99+i*.1,100.8+i*.1) for i in range(12)]
        self.assertEqual(read_pre_move_pressure(build(rows)), read_pre_move_pressure(build(rows + [(150,160,140,155)])[:-1]))
    def test_nonchronological_data_fails_closed(self):
        rows = build([(100,101,99,100)]*36)
        rows[-1] = Candle(rows[-2].time,100,101,99,100)
        self.assertEqual(read_pre_move_pressure(rows)["status"], "UNAVAILABLE")
    def test_output_never_authorizes_trading(self):
        rows = [(100,101,99,100)]*24 + [(100+i*.1,101+i*.1,99+i*.1,100.8+i*.1) for i in range(12)]
        out = read_pre_move_pressure(build(rows))
        self.assertTrue(out["research_only"])
        self.assertFalse(out["actionable"])

if __name__ == "__main__":
    unittest.main()
