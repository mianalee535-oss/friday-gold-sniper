"""Tests for the two-sided Jaal Control research MVP."""
import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_jaal import build_jaal_map, evaluate_jaal_entries


def candles(count=20, start=None, step=5):
    start = start or datetime(2026, 12, 30, 0, 0, tzinfo=timezone.utc)
    rows = []
    for i in range(count):
        price = 100.0 + (0.1 if i % 2 else -0.1)
        stamp = start + timedelta(minutes=step * i)
        rows.append(Candle(stamp.isoformat(), price, price + 0.5,
                           price - 0.5, price + 0.05))
    return rows


class JaalControlTests(unittest.TestCase):
    def test_map_contains_prior_day_high_low_and_two_sided_scenarios(self):
        m5 = candles(40, datetime(2026, 12, 30, 0, 0, tzinfo=timezone.utc))
        m15 = candles(40, datetime(2026, 12, 30, 0, 0, tzinfo=timezone.utc), 15)
        # Make the latest M5 date the next day so the prior-day levels are explicit.
        m5 += candles(20, datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc))
        result = build_jaal_map({"M5": m5, "M15": m15})
        self.assertEqual(result["status"], "MAPPED")
        sources = {level["source"] for level in result["levels"]}
        self.assertIn("PDH", sources)
        self.assertIn("PDL", sources)
        self.assertTrue(all(level["scenarios"] == ["SWEEP_REVERSAL", "BREAK_FLIP"]
                            for level in result["levels"]))
        for level in result["levels"]:
            templates = level["scenario_templates"]
            expected_sweep, expected_flip = (
                ("SELL", "BUY") if level["kind"] == "BUY_SIDE" else ("BUY", "SELL")
            )
            self.assertEqual(templates["SWEEP_REVERSAL"]["direction"], expected_sweep)
            self.assertEqual(templates["BREAK_FLIP"]["direction"], expected_flip)
            self.assertEqual(templates["SWEEP_REVERSAL"]["aggressive_entry"],
                             "DISPLACEMENT_BODY_MIDPOINT_LIMIT")
        self.assertTrue(all(level["level_id"] for level in result["levels"]))
        self.assertLessEqual(len(result["levels"]), 16)


    def test_missing_prior_day_is_reported_not_fabricated(self):
        m5 = candles(20, datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc))
        m15 = candles(20, datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc), 15)
        result = build_jaal_map({"M5": m5, "M15": m15})
        self.assertEqual(result["missing_sources"], ["PDH", "PDL"])
        self.assertIn("not fabricated", result["coverage_note"])
        self.assertFalse(any(x["source"] in ("PDH", "PDL") for x in result["levels"]))

    def test_aggressive_sell_side_break_flip_uses_body_midpoint(self):
        rows = candles(16)
        rows[-2] = Candle(rows[-2].time, 100.2, 100.6, 99.8, 100.1)
        rows[-1] = Candle(rows[-1].time, 101.0, 101.2, 97.8, 98.0)
        level = {"level_id": "sell100", "kind": "SELL_SIDE", "price": 100.0,
                 "source": "TEST", "scenarios": ["SWEEP_REVERSAL", "BREAK_FLIP"]}
        target = {"level_id": "lower", "kind": "SELL_SIDE", "price": 95.0,
                  "source": "TEST_TARGET", "scenarios": []}
        result = evaluate_jaal_entries({"M5": rows}, {"levels": [level, target]})
        aggressive = [x for x in result["candidates"]
                      if x["entry_model"] == "AGGRESSIVE" and x["setup"] == "BREAK_FLIP"]
        self.assertEqual(len(aggressive), 1)
        self.assertEqual(aggressive[0]["direction"], "SELL")
        self.assertEqual(aggressive[0]["entry"], 99.5)
        self.assertFalse(aggressive[0]["actionable"])
        self.assertEqual(aggressive[0]["target1"], 95.01)


    def test_confirmed_sell_side_break_flip_uses_retest_rejection(self):
        rows = candles(16)
        rows[-2] = Candle(rows[-2].time, 99.8, 100.0, 99.4, 99.6)
        rows[-1] = Candle(rows[-1].time, 99.8, 100.1, 98.8, 99.0)
        level = {"level_id": "sell100", "kind": "SELL_SIDE", "price": 100.0,
                 "source": "TEST", "scenarios": ["SWEEP_REVERSAL", "BREAK_FLIP"]}
        target = {"level_id": "lower", "kind": "SELL_SIDE", "price": 95.0,
                  "source": "TEST_TARGET", "scenarios": []}
        result = evaluate_jaal_entries({"M5": rows}, {"levels": [level, target]})
        confirmed = [x for x in result["candidates"]
                     if x["entry_model"] == "CONFIRMED" and x["setup"] == "BREAK_FLIP"]
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(confirmed[0]["direction"], "SELL")
        self.assertEqual(confirmed[0]["entry"], 99.0)
        self.assertFalse(confirmed[0]["actionable"])

    def test_opposing_same_scan_candidates_are_blocked_as_ambiguous(self):
        rows = candles(16)
        rows[-2] = Candle(rows[-2].time, 100.2, 100.6, 99.8, 100.1)
        rows[-1] = Candle(rows[-1].time, 101.0, 101.2, 97.8, 98.0)
        levels = [
            {"level_id": "sell100", "kind": "SELL_SIDE", "price": 100.0,
             "source": "TEST", "scenarios": []},
            {"level_id": "buy99", "kind": "BUY_SIDE", "price": 99.0,
             "source": "TEST", "scenarios": []},
            {"level_id": "lower", "kind": "SELL_SIDE", "price": 95.0,
             "source": "TEST_TARGET", "scenarios": []},
            {"level_id": "upper", "kind": "BUY_SIDE", "price": 105.0,
             "source": "TEST_TARGET", "scenarios": []},
        ]
        result = evaluate_jaal_entries({"M5": rows}, {"levels": levels})
        if result["candidate_count"]:
            self.assertTrue(result["conflict"] or len(
                {x["direction"] for x in result["candidates"]}) == 1)
        self.assertFalse(any(x["actionable"] for x in result["candidates"]))

    def test_malformed_mapped_levels_fail_closed(self):
        rows = candles(20)
        invalid_levels = [
            [None],
            [{"kind": "BUY_SIDE", "level_id": "x", "source": "TEST", "price": float("nan")}],
            [{"kind": "UNKNOWN", "level_id": "x", "source": "TEST", "price": 100.0}],
            [{"kind": "BUY_SIDE", "source": "TEST", "price": 100.0}],
        ]
        for levels in invalid_levels:
            with self.subTest(levels=levels):
                result = evaluate_jaal_entries({"M5": rows}, {"levels": levels})
                self.assertEqual(result["status"], "WAIT")
                self.assertEqual(result["candidates"], [])

    def test_invalid_or_naive_candles_fail_closed(self):
        rows = candles(20)
        rows[-1] = Candle("2026-12-31T01:35:00", 100, 101, 99, 100)
        result = build_jaal_map({"M5": rows, "M15": candles(20, step=15)})
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_no_candidates_is_explicit_and_not_actionable(self):
        rows = candles(20)
        levels = [{"level_id": "far", "kind": "BUY_SIDE", "price": 1000.0,
                   "source": "TEST", "scenarios": []}]
        result = evaluate_jaal_entries({"M5": rows}, {"levels": levels})
        self.assertEqual(result["status"], "NO_CANDIDATE")
        self.assertFalse(result["actionable"])


if __name__ == "__main__":
    unittest.main()
