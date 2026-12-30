import unittest
from datetime import datetime, timezone

from friday2_core import (
    Candle, Zone, parse_closed_candles, ema, atr, swing_points,
    equal_levels, detect_fvg, risk_gate, structure_snapshot,
)


class Friday2CoreTests(unittest.TestCase):
    def test_parse_excludes_forming_candle_and_sorts(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        raw = [
            {"datetime": "2026-01-01T12:15:00Z", "open": 10, "high": 12, "low": 9, "close": 11},
            {"datetime": "2026-01-01T12:00:00Z", "open": 10, "high": 12, "low": 9, "close": 11},
        ]
        got = parse_closed_candles(raw, now, 15)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].time, "2026-01-01T12:00:00+00:00")

    def test_parse_rejects_bad_ohlc(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        raw = [{"datetime": "2026-01-01T12:00:00Z", "open": 10, "high": 9, "low": 8, "close": 11}]
        self.assertEqual(parse_closed_candles(raw, now, 15), [])

    def test_parse_requires_timezone_aware_now(self):
        with self.assertRaises(ValueError):
            parse_closed_candles([], datetime(2026, 1, 1), 15)

    def test_ema(self):
        self.assertIsNone(ema([1, 2], 3))
        self.assertAlmostEqual(ema([1, 2, 3], 3), 2.0)

    def test_atr(self):
        candles = [
            Candle(str(i), 10, 12, 9, 11) for i in range(4)
        ]
        self.assertAlmostEqual(atr(candles, 2), 3.0)

    def test_equal_levels_rounds_to_two_decimals(self):
        self.assertEqual(equal_levels([(1, 2000.01), (2, 2000.04)], 0.1), [2000.03])

    def test_fvg_bullish_and_bearish(self):
        bullish = [
            Candle("1", 10, 11, 9, 10),
            Candle("2", 10, 12, 10, 11),
            Candle("3", 13, 14, 12, 13),
        ]
        bearish = [
            Candle("1", 10, 12, 9, 11),
            Candle("2", 10, 11, 9, 10),
            Candle("3", 7, 8, 6, 7),
        ]
        self.assertEqual(detect_fvg(bullish, "M15")[0].kind, "BULL_FVG")
        self.assertEqual(detect_fvg(bearish, "M15")[0].kind, "BEAR_FVG")

    def test_risk_gate_accepts_valid_buy(self):
        result = risk_gate("BUY", 2000, 1990, 2015, 5)
        self.assertEqual(result.status, "READY")
        self.assertEqual(result.risk_points, 10)

    def test_risk_gate_rejects_stop_over_hard_cap(self):
        result = risk_gate("BUY", 2000, 1988, 2020, 5)
        self.assertEqual(result.status, "SKIP")
        self.assertIn("exceeds hard cap", result.reason)

    def test_risk_gate_rejects_low_reward_risk(self):
        result = risk_gate("BUY", 2000, 1990, 2010, 5)
        self.assertEqual(result.status, "SKIP")
        self.assertIn("below 1.40", result.reason)

    def test_risk_gate_waits_for_opposing_zone(self):
        zone = Zone("SUPPLY", 2005, 2010, "M15", "t")
        result = risk_gate("BUY", 2000, 1990, 2020, 5, opposing_zone=zone)
        self.assertEqual(result.status, "WAIT")

    def test_structure_snapshot_not_ready_with_short_history(self):
        result = structure_snapshot([], "M15", 1.0)
        self.assertFalse(result["ready"])


if __name__ == "__main__":
    unittest.main()
