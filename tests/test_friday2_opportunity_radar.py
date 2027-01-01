"""Tests for the five-engine F.R.I.D.A.Y. 2.0 Opportunity Radar."""
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from friday2_core import Candle
from friday2_opportunity_radar import (
    liquidity_map, detect_scenarios, location_and_risk_gate,
    audit_opportunities, evaluate_opportunity_radar,
)

TZ = ZoneInfo("Asia/Muscat")


def series(count=40, start=None, step=5):
    start = start or datetime(2026, 12, 30, 0, 0, tzinfo=TZ)
    rows = []
    for i in range(count):
        p = 2000 + (i % 4) * 0.1
        rows.append(Candle((start + timedelta(minutes=step*i)).isoformat(),
                           p, p + 0.4, p - 0.4, p + 0.05))
    return rows


class OpportunityRadarTests(unittest.TestCase):
    def test_liquidity_map_includes_prior_day_and_asian_levels(self):
        m5 = series(120, datetime(2026, 12, 30, 0, 0, tzinfo=TZ), 5)
        m15 = series(60, datetime(2026, 12, 30, 0, 0, tzinfo=TZ), 15)
        # Extend M5 into the following day so prior-day and Asian levels are observable.
        m5 += series(120, datetime(2026, 12, 31, 0, 0, tzinfo=TZ), 5)
        result = liquidity_map({"M5": m5, "M15": m15})
        sources = {x["source"] for x in result["levels"]}
        self.assertEqual(result["status"], "MAPPED")
        self.assertTrue({"PDH", "PDL", "ASIAN_HIGH", "ASIAN_LOW"} <= sources)
        self.assertFalse(result["coverage"]["previous_day_complete"])
        self.assertTrue(result["coverage"]["asian_session_complete"])
        self.assertEqual(result["coverage"]["status"], "PROVISIONAL_NOT_ATTESTED")

    def test_partial_asian_session_is_not_mapped_as_completed_levels(self):
        m5 = series(48, datetime(2026, 12, 31, 0, 0, tzinfo=TZ), 5)
        m15 = series(20, datetime(2026, 12, 31, 0, 0, tzinfo=TZ), 15)
        out = liquidity_map({"M5": m5, "M15": m15})
        self.assertFalse(out["coverage"]["asian_session_complete"])
        self.assertFalse(any(x["source"].startswith("ASIAN_") for x in out["levels"]))

    def test_single_candle_trigger_emits_aggressive_only(self):
        rows = series(16)
        rows[-2] = Candle(rows[-2].time, 2000.2, 2000.6, 1999.4, 2000.1)
        rows[-1] = Candle(rows[-1].time, 1999.9, 2000.8, 1999.9, 2000.5)
        levels = [{"level_id": "liq", "kind": "SELL_SIDE", "price": 2000.0,
                   "source": "EQL"},
                  {"level_id": "target", "kind": "BUY_SIDE", "price": 2010.0,
                   "source": "PDH"}]
        result = detect_scenarios(rows, levels)
        self.assertGreater(result["candidate_count"], 0)
        self.assertTrue(all(x["research_only"] and not x["actionable"]
                            for x in result["candidates"]))
        self.assertTrue(any(x["entry_model"] == "AGGRESSIVE" for x in result["candidates"]))
        self.assertFalse(any(x["entry_model"] == "CONFIRMED" for x in result["candidates"]))

    def test_confirmed_entry_requires_a_distinct_prior_trigger_and_retest(self):
        rows = series(20)
        p = 2000.0
        # Prior candle is a genuine bullish break; latest candle is a separate
        # retest/rejection. No confirmation may be emitted on the break candle.
        rows[-3] = Candle(rows[-3].time, 1999.8, 2000.1, 1999.6, 1999.9)
        rows[-2] = Candle(rows[-2].time, 2000.2, 2001.0, 2000.1, 2000.8)
        rows[-1] = Candle(rows[-1].time, 2000.7, 2001.2, 2000.0, 2001.1)
        levels = [{"level_id": "liq", "kind": "BUY_SIDE", "price": p,
                   "source": "PDH"},
                  {"level_id": "target", "kind": "BUY_SIDE", "price": 2010.0,
                   "source": "PDH2"}]
        result = detect_scenarios(rows, levels)
        confirmed = [x for x in result["candidates"] if x["entry_model"] == "CONFIRMED"]
        self.assertTrue(confirmed, "a valid distinct retest must emit CONFIRMED")
        self.assertTrue(all(x["trigger_time"] == rows[-1].time for x in confirmed))
        self.assertTrue(result["parameters"]["confirmed_requires_subsequent_retest"])

    def test_no_confirmed_entry_on_same_candle_as_initial_break(self):
        rows = series(20)
        rows[-2] = Candle(rows[-2].time, 1999.8, 2000.1, 1999.6, 1999.9)
        rows[-1] = Candle(rows[-1].time, 2000.2, 2001.0, 2000.1, 2000.8)
        levels = [{"level_id": "liq", "kind": "BUY_SIDE", "price": 2000.0,
                   "source": "PDH"},
                  {"level_id": "target", "kind": "BUY_SIDE", "price": 2010.0,
                   "source": "PDH2"}]
        result = detect_scenarios(rows, levels)
        self.assertFalse(any(x["entry_model"] == "CONFIRMED"
                             for x in result["candidates"]))

    def test_previous_trading_date_is_used_after_calendar_gap(self):
        m5 = series(120, datetime(2026, 12, 24, 0, 0, tzinfo=TZ), 5)
        m5 += series(120, datetime(2026, 12, 28, 0, 0, tzinfo=TZ), 5)
        m15 = series(60, datetime(2026, 12, 24, 0, 0, tzinfo=TZ), 15)
        m15 += series(60, datetime(2026, 12, 28, 0, 0, tzinfo=TZ), 15)
        result = liquidity_map({"M5": m5, "M15": m15})
        self.assertEqual(result["status"], "MAPPED")
        prior = [x for x in result["levels"] if x["source"] == "PDH"]
        self.assertTrue(prior)
        self.assertIn("2026-12-24", prior[0]["formed_at"])

    def test_location_veto_overrides_other_quality(self):
        c = {"candidate_id": "x", "direction": "SELL", "entry": 2000.0, "stop": 2005.0}
        out = location_and_risk_gate(c, [{"kind": "DEMAND", "low": 1998, "high": 2002}])
        self.assertEqual(out["status"], "BLOCKED_LOCATION")

    def test_eleven_point_cap_is_hard(self):
        c = {"direction": "BUY", "entry": 2000.0, "stop": 1988.9, "target1": 2020.0}
        out = location_and_risk_gate(c, [], {"attested": True,
                                              "usd_per_point_per_lot": 1.0})
        self.assertEqual(out["status"], "BLOCKED_STOP")

    def test_fifteen_dollar_gate_fails_closed_without_attested_contract(self):
        c = {"direction": "BUY", "entry": 2000.0, "stop": 1995.0, "target1": 2010.0}
        out = location_and_risk_gate(c, [], None)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("$15", out["reason"])

    def test_attested_contract_spec_calculates_position_size_but_never_actionable(self):
        c = {"direction": "BUY", "entry": 2000.0, "stop": 1995.0, "target1": 2010.0}
        out = location_and_risk_gate(c, [], {"attested": True,
            "usd_per_point_per_lot": 10.0, "evidence_id": "fixture"})
        self.assertEqual(out["status"], "RESEARCH_PASS")
        self.assertAlmostEqual(out["max_position_lots"], 0.3)
        self.assertFalse(out["actionable"])

    def test_audit_keeps_no_fill_and_missed_move_records(self):
        c = {"candidate_id": "a", "level_id": "l", "setup": "SWEEP_REVERSAL",
             "direction": "BUY", "entry_model": "AGGRESSIVE"}
        out = audit_opportunities([c], {"a": {"status": "NO_FILL", "filled": False,
            "missed_move_points": 18.5, "miss_reason": "limit not touched"}})
        self.assertEqual(out["candidate_count"], 1)
        self.assertEqual(out["missed_count"], 1)
        self.assertEqual(out["records"][0]["missed_move_points"], 18.5)

    def test_integrated_radar_runs_all_five_engines_and_keeps_permission_separate(self):
        m5 = series(120, datetime(2026, 12, 30, 0, 0, tzinfo=TZ), 5)
        m15 = series(60, datetime(2026, 12, 30, 0, 0, tzinfo=TZ), 15)
        m5 += series(120, datetime(2026, 12, 31, 0, 0, tzinfo=TZ), 5)
        out = evaluate_opportunity_radar({"M5": m5, "M15": m15})
        self.assertEqual(set(out["engines"].values()), {"RAN"})
        self.assertFalse(out["actionable"])
        self.assertEqual(out["audit"]["candidate_count"], len(out["candidates"]))

    def test_invalid_history_fails_closed(self):
        out = liquidity_map({"M5": [], "M15": []})
        self.assertEqual(out["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
