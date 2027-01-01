import unittest
import tempfile
from pathlib import Path
from friday2_state import load_state, save_state, record_signal, empty_state
from datetime import datetime, timezone, timedelta

from friday2_core import (
    Candle, Zone, parse_closed_candles, ema, atr, swing_points,
    equal_levels, detect_fvg, risk_gate, structure_snapshot,
    detect_supply_demand_zones, detect_order_blocks, classify_zone_reactions, detect_liquidity_sweeps, detect_breakout_retests, monitor_position, signal_lifecycle, analyze_xauusd_setup, analyze_twelvedata_payloads, evaluate_trade_path, summarize_backtest_results,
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

    def test_parse_normalizes_offsets_before_sorting_and_deduplication(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        raw = [
            {"datetime": "2026-01-01T13:00:00+01:00", "open": 2000,
             "high": 2001, "low": 1999, "close": 2000},
            {"datetime": "2026-01-01T12:00:00Z", "open": 2000,
             "high": 2001, "low": 1999, "close": 2000},
            {"datetime": "2026-01-01T11:45:00-01:00", "open": 2000,
             "high": 2001, "low": 1999, "close": 2000},
        ]
        got = parse_closed_candles(raw, now, 15)
        self.assertEqual([c.time for c in got], [
            "2026-01-01T12:00:00+00:00",
            "2026-01-01T12:45:00+00:00",
        ])

    def test_parse_discards_conflicting_duplicate_instants(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        raw = [
            {"datetime": "2026-01-01T12:00:00Z", "open": 2000,
             "high": 2001, "low": 1999, "close": 2000},
            {"datetime": "2026-01-01T13:00:00+01:00", "open": 2000,
             "high": 2002, "low": 1999, "close": 2001},
        ]
        self.assertEqual(parse_closed_candles(raw, now, 15), [])

    def test_parse_rejects_bad_ohlc(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        raw = [{"datetime": "2026-01-01T12:00:00Z", "open": 10, "high": 9, "low": 8, "close": 11}]
        self.assertEqual(parse_closed_candles(raw, now, 15), [])

    def test_parse_rejects_nonpositive_xauusd_prices(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        raw = [{"datetime": "2026-01-01T12:00:00Z", "open": 0, "high": 9,
                "low": 0, "close": 8}]
        self.assertEqual(parse_closed_candles(raw, now, 15), [])

    def test_parse_rejects_naive_provider_timestamp(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        raw = [{"datetime": "2026-01-01 12:00:00", "open": 2000,
                "high": 2001, "low": 1999, "close": 2000}]
        self.assertEqual(parse_closed_candles(raw, now, 15), [])

    def test_parse_rejects_boolean_ohlc_prices(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        for key in ("open", "high", "low", "close"):
            row = {"datetime": "2026-01-01T12:00:00Z",
                   "open": 2000, "high": 2001,
                   "low": 1999, "close": 2000}
            row[key] = True
            with self.subTest(field=key):
                self.assertEqual(parse_closed_candles([row], now, 15), [])

    def test_parse_rejects_invalid_interval(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        for interval in (0, -5, 1.5, True):
            with self.subTest(interval=interval):
                with self.assertRaises(ValueError):
                    parse_closed_candles([], now, interval)

    def test_parse_requires_timezone_aware_now(self):
        with self.assertRaises(ValueError):
            parse_closed_candles([], datetime(2026, 1, 1), 15)

    def test_ema(self):
        self.assertIsNone(ema([1, 2], 3))
        self.assertAlmostEqual(ema([1, 2, 3], 3), 2.0)

    def test_ema_prefix_series_matches_every_existing_ema_prefix(self):
        from friday2_core import ema_prefix_series

        values = [1900.0 + ((i * 19) % 37) * 0.17 for i in range(257)]
        for period in (1, 2, 20):
            series = ema_prefix_series(values, period)
            self.assertEqual(len(series), len(values))
            for end in range(1, len(values) + 1):
                self.assertEqual(
                    series[end - 1], ema(values[:end], period),
                    f"period={period}, prefix={end}",
                )

    def test_atr(self):
        candles = [
            Candle(str(i), 10, 12, 9, 11) for i in range(4)
        ]
        self.assertAlmostEqual(atr(candles, 2), 3.0)

    def test_atr_suffix_optimization_matches_full_history_reference(self):
        for count in (15, 16, 30, 100, 257):
            candles = []
            for i in range(count):
                close = 1900.0 + ((i * 17) % 31) * 0.13
                candles.append(Candle(
                    str(i), close - 0.2, close + 0.7 + (i % 3) * 0.1,
                    close - 0.8 - (i % 5) * 0.1, close,
                ))
            for period in (1, 2, 14):
                if count < period + 1:
                    continue
                true_ranges = []
                for i in range(1, len(candles)):
                    current, previous = candles[i], candles[i - 1]
                    true_ranges.append(max(
                        current.high - current.low,
                        abs(current.high - previous.close),
                        abs(current.low - previous.close),
                    ))
                reference = sum(true_ranges[-period:]) / period
                self.assertEqual(atr(candles, period), reference,
                                 f"count={count}, period={period}")

    def test_atr_is_sma_of_true_ranges_not_wilder_smoothing(self):
        candles = [
            Candle("1", 10, 12, 9, 11),
            Candle("2", 12, 15, 10, 14),  # TR = 5
            Candle("3", 12, 13, 11, 12),  # TR = 3
        ]
        self.assertAlmostEqual(atr(candles, 2), 4.0)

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

    def test_risk_gate_rejects_nonfinite_tp2_configuration(self):
        result = risk_gate("BUY", 2000, 1990, 2015, 5, target2_rr=float("nan"))
        self.assertEqual(result.status, "SKIP")

    def test_risk_gate_rejects_boolean_numeric_inputs(self):
        for field in ("entry", "stop", "target1", "atr_value",
                      "max_stop_points", "target2_rr"):
            values = {
                "entry": 2000, "stop": 1990, "target1": 2015,
                "atr_value": 5, "max_stop_points": 11, "target2_rr": 2.0,
            }
            values[field] = True
            with self.subTest(field=field):
                result = risk_gate(
                    "BUY", values["entry"], values["stop"], values["target1"],
                    values["atr_value"], max_stop_points=values["max_stop_points"],
                    target2_rr=values["target2_rr"],
                )
                self.assertEqual(result.status, "SKIP")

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

    def test_risk_gate_calculates_tp2(self):
        result = risk_gate("BUY", 2000, 1990, 2015, 5)
        self.assertEqual(result.status, "READY")
        self.assertEqual(result.target2, 2020.0)

    def test_backtest_assumes_stop_first_when_same_candle_hits_both(self):
        candle = Candle("t", 2000, 2022, 1989, 2010)
        result = evaluate_trade_path("BUY", 2000, 1990, 2015, 2020, [candle])
        self.assertEqual(result["status"], "STOP")
        self.assertEqual(result["realized_r"], -1.0)

    def test_backtest_books_partial_then_stop(self):
        candles = [
            Candle("tp1", 2000, 2016, 1998, 2010),
            Candle("stop", 2005, 2008, 1989, 1995),
        ]
        result = evaluate_trade_path("BUY", 2000, 1990, 2015, 2020, candles)
        self.assertEqual(result["status"], "TP1_THEN_STOP")
        self.assertEqual(result["realized_r"], 0.25)

    def test_backtest_books_tp1_and_tp2(self):
        candle = Candle("tp2", 2000, 2021, 1998, 2018)
        result = evaluate_trade_path("BUY", 2000, 1990, 2015, 2020, [candle])
        self.assertEqual(result["status"], "TP2")
        self.assertEqual(result["realized_r"], 1.75)

    def test_backtest_rejects_boolean_position_levels(self):
        result = evaluate_trade_path(
            "BUY", True, 1990, 2015, 2020, []
        )
        self.assertEqual(result["status"], "INVALID")

    def test_backtest_rejects_nonchronological_future_candles(self):
        candles = [
            Candle("2026-01-01T12:05:00+00:00", 2000, 2001, 1999, 2000),
            Candle("2026-01-01T12:00:00+00:00", 2000, 2001, 1999, 2000),
        ]
        result = evaluate_trade_path(
            "BUY", 2000, 1990, 2015, 2020, candles
        )
        self.assertEqual(result["status"], "INVALID")

    def test_backtest_rejects_malformed_future_candles(self):
        bad_candles = [
            [Candle("bad", 2000, 1990, 1995, 2000)],
            [Candle("bad", True, 2001, 1999, 2000)],
            [Candle("bad", 2000, 2001, 2002, 2000)],
            [Candle("same", 2000, 2001, 1999, 2000),
             Candle("same", 2000, 2001, 1999, 2000)],
        ]
        for candles in bad_candles:
            with self.subTest(candles=candles):
                result = evaluate_trade_path(
                    "BUY", 2000, 1990, 2015, 2020, candles
                )
                self.assertEqual(result["status"], "INVALID")

    def test_backtest_handles_sell_tp2(self):
        candle = Candle("tp2", 2000, 2001, 1979, 1982)
        result = evaluate_trade_path("SELL", 2000, 2010, 1985, 1980, [candle])
        self.assertEqual(result["status"], "TP2")
        self.assertEqual(result["realized_r"], 1.75)

    def test_risk_gate_accepts_valid_sell_and_calculates_tp2(self):
        result = risk_gate("SELL", 2000, 2010, 1985, 5)
        self.assertEqual(result.status, "READY")
        self.assertEqual(result.target2, 1980.0)

    def test_backtest_summary_calculates_expectancy_and_drawdown(self):
        results = [
            {"status": "TP2", "realized_r": 1.75},
            {"status": "STOP", "realized_r": -1.0},
            {"status": "TP1_THEN_STOP", "realized_r": 0.25},
            {"status": "OPEN", "realized_r": 0.75},
            {"status": "INVALID", "realized_r": 0.0},
        ]
        summary = summarize_backtest_results(results)
        self.assertEqual(summary["closed_trades"], 3)
        self.assertEqual(summary["win_rate_pct"], 66.67)
        self.assertEqual(summary["expectancy_r"], 0.3333)
        self.assertEqual(summary["max_drawdown_r"], 1.0)

    def test_backtest_summary_handles_no_closed_trades(self):
        result = summarize_backtest_results([{"status": "OPEN", "realized_r": 0.75}])
        self.assertEqual(result["status"], "NO_CLOSED_TRADES")
        self.assertIsNone(result["expectancy_r"])

    def test_risk_gate_caps_tp2_before_opposing_zone(self):
        zone = Zone("SUPPLY", 2018, 2022, "M15", "t")
        result = risk_gate("BUY", 2000, 1990, 2015, 5, opposing_zone=zone)
        self.assertEqual(result.status, "READY")
        self.assertEqual(result.target2, 2017.99)

    def test_supply_demand_zones_include_confirmed_swings(self):
        candles = [
            Candle("0", 10, 11, 9, 10),
            Candle("1", 10, 12, 9, 11),
            Candle("2", 11, 15, 10, 12),
            Candle("3", 12, 13, 10, 11),
            Candle("4", 11, 12, 10, 11),
        ]
        zones = detect_supply_demand_zones(candles, "M15", 1.0)
        self.assertTrue(any(z.kind == "SUPPLY" and z.high == 15 for z in zones))

    def test_liquidity_sweep_requires_wick_and_close_back_inside(self):
        candles = [
            Candle("0", 10, 11, 9, 10),
            Candle("1", 10, 12, 9, 11),
            Candle("2", 11, 15, 10, 12),
            Candle("3", 12, 13, 10, 11),
            Candle("4", 11, 12, 10, 11),
            Candle("5", 12, 16, 11, 14),
        ]
        sweeps = detect_liquidity_sweeps(candles, 0.1)
        self.assertTrue(any(s["kind"] == "BUY_SIDE_SWEEP" for s in sweeps))

    def test_zone_reaction_requires_bullish_close_above_demand(self):
        zone = Zone("DEMAND", 1990, 1995, "M5", "formed")
        candles = [
            Candle("formed", 1994, 1997, 1990, 1992),
            Candle("touch", 1993, 1998, 1992, 1996),
        ]
        result = classify_zone_reactions(candles, [zone])
        self.assertEqual(result[0]["status"], "BULLISH_REJECTION")
        self.assertEqual(result[0]["reaction_time"], "touch")

    def test_zone_reaction_ignores_candles_before_zone_confirmation(self):
        zone = Zone("DEMAND", 1990, 1995, "M5", "pivot",
                    confirmed_at="confirmed")
        candles = [
            Candle("pivot", 1994, 1997, 1990, 1992),
            Candle("pre-confirmation-touch", 1992, 1998, 1991, 1997),
            Candle("confirmed", 1993, 1996, 1992, 1994),
            Candle("after", 1997, 1998, 1996, 1997),
        ]
        result = classify_zone_reactions(candles, [zone])
        self.assertEqual(result[0]["status"], "NOT_TESTED")

    def test_zone_touch_without_confirmation_is_not_rejection(self):
        zone = Zone("SUPPLY", 2005, 2010, "M15", "formed")
        candles = [
            Candle("formed", 2007, 2011, 2006, 2008),
            Candle("touch", 2008, 2011, 2007, 2009),
        ]
        result = classify_zone_reactions(candles, [zone])
        self.assertEqual(result[0]["status"], "TOUCHED_NO_CONFIRMATION")

    def test_snapshot_exposes_new_structure_fields(self):
        candles = [Candle(str(i), 10+i*0.1, 11+i*0.1, 9+i*0.1, 10.5+i*0.1) for i in range(25)]
        result = structure_snapshot(candles, "M15", 1.0)
        self.assertTrue(result["ready"])
        self.assertIn("supply_demand", result)
        self.assertIn("order_blocks", result)
        self.assertIn("liquidity_sweeps", result)
        self.assertIn("breakout_retests", result)

    def test_lightweight_snapshot_skips_display_only_detectors(self):
        candles = [Candle(str(i), 10+i*0.1, 11+i*0.1, 9+i*0.1, 10.5+i*0.1) for i in range(25)]
        detailed = structure_snapshot(candles, "M15", 1.0)
        light = structure_snapshot(candles, "M15", 1.0, include_details=False)
        self.assertEqual(light["ema20"], detailed["ema20"])
        self.assertEqual(light["atr14"], detailed["atr14"])
        self.assertNotIn("supply_demand", light)
        self.assertNotIn("order_blocks", light)
        self.assertNotIn("zone_reactions", light)

    def test_monitor_position_alerts_partial_profit_at_tp1(self):
        candles = [Candle("t", 2000, 2016, 1998, 2010)]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles)
        self.assertEqual(result["status"], "TP1_PARTIAL_ALERT")
        self.assertTrue(result["partial_profit"])
        self.assertFalse(result["reversal_risk"])

    def test_monitor_position_detects_tp1_in_earlier_closed_candle(self):
        candles = [
            Candle("tp1", 2000, 2016, 1998, 2010),
            Candle("retrace", 2010, 2012, 2005, 2008),
        ]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles)
        self.assertEqual(result["status"], "TP1_PARTIAL_ALERT")
        self.assertTrue(result["partial_profit"])
        self.assertEqual(result["event_candle"], "tp1")

    def test_monitor_position_detects_tp2_after_tp1_alert_in_same_scan(self):
        candles = [
            Candle("tp1", 2000, 2016, 1998, 2010),
            Candle("tp2", 2015, 2022, 2012, 2020),
        ]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles)
        self.assertEqual(result["status"], "TP2_TOUCHED")
        self.assertTrue(result["partial_profit"])
        self.assertTrue(result["tp1_touched"])
        self.assertTrue(result["tp2_touched"])
        self.assertEqual(result["event_candle"], "tp2")

    def test_monitor_position_detects_stop_after_tp1_alert_in_same_scan(self):
        candles = [
            Candle("tp1", 2000, 2016, 1998, 2010),
            Candle("later-stop", 2005, 2008, 1989, 1995),
        ]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles)
        self.assertEqual(result["status"], "STOP_TOUCHED")
        self.assertTrue(result["partial_profit"])
        self.assertTrue(result["tp1_touched"])
        self.assertTrue(result["stop_touched"])
        self.assertEqual(result["event_candle"], "later-stop")

    def test_monitor_position_detects_stop_after_partial_was_taken(self):
        candles = [
            Candle("tp1", 2000, 2016, 1998, 2010),
            Candle("stop", 2005, 2008, 1989, 1995),
        ]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles,
                                  partial_taken=True)
        self.assertEqual(result["status"], "STOP_TOUCHED")
        self.assertTrue(result["stop_touched"])

    def test_monitor_position_does_not_repeat_partial_alert(self):
        candles = [Candle("t", 2000, 2016, 1998, 2010)]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles,
                                  partial_taken=True)
        self.assertEqual(result["status"], "MONITOR")
        self.assertFalse(result["partial_profit"])

    def test_monitor_position_warns_on_supply_rejection(self):
        candles = [Candle("t", 2010, 2020, 2008, 2012)]
        supply = Zone("SUPPLY", 2015, 2025, "M15", "formed")
        result = monitor_position("BUY", 2000, 1990, 2015, 2030, candles,
                                  opposing_zones=[supply])
        self.assertTrue(result["reversal_risk"])
        self.assertIn("opposing_zone_close", result["reversal_reasons"])

    def test_monitor_stop_and_tp1_same_candle_does_not_emit_partial_alert(self):
        candles = [Candle("t", 2000, 2016, 1989, 2010)]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles)
        self.assertEqual(result["status"], "STOP_TOUCHED")
        self.assertFalse(result["partial_profit"])

    def test_monitor_position_detects_stop_touch(self):
        candles = [Candle("t", 1992, 1995, 1989, 1991)]
        result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles)
        self.assertEqual(result["status"], "STOP_TOUCHED")

    def test_monitor_position_rejects_bad_candle_sequences(self):
        cases = [
            [Candle("2026-01-01T12:05:00+00:00", 2000, 2010, 1995, 2005),
             Candle("2026-01-01T12:00:00+00:00", 2005, 2015, 2000, 2010)],
            [Candle("t1", 2000, 2010, 1995, 2005),
             Candle("t1", 2005, 2015, 2000, 2010)],
            [Candle("t1", 2000, 2010, 1995, 2005),
             Candle("t2", 2005, 2015, 2000, True)],
            [Candle("t1", 2000, 1990, 1995, 2005)],
        ]
        for candles in cases:
            with self.subTest(candles=candles):
                result = monitor_position("BUY", 2000, 1990, 2015, 2020, candles)
                self.assertEqual(result["status"], "WAIT")
                self.assertFalse(result["partial_profit"])
                self.assertFalse(result["reversal_risk"])

    def test_signal_lifecycle_validates_new_xauusd_signal(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        signal = {"symbol": "XAUUSD", "timeframe": "M15", "direction": "BUY",
                  "entry": 2000, "stop": 1990, "target1": 2015,
                  "candle_time": "2026-01-01T12:00:00Z"}
        result = signal_lifecycle(signal, now)
        self.assertEqual(result["status"], "VALID")
        self.assertIn("signal_id", result)

    def test_signal_lifecycle_rejects_boolean_and_string_price_levels(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        base = {"symbol": "XAUUSD", "timeframe": "M15", "direction": "BUY",
                "entry": 2000, "stop": 1990, "target1": 2015,
                "candle_time": "2026-01-01T12:00:00Z"}
        for field in ("entry", "stop", "target1"):
            for invalid in (True, "2000"):
                signal = dict(base)
                signal[field] = invalid
                with self.subTest(field=field, invalid=invalid):
                    self.assertEqual(signal_lifecycle(signal, now)["status"], "REJECTED")

    def test_signal_lifecycle_rejects_non_positive_price_levels(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        base = {"symbol": "XAUUSD", "timeframe": "M15", "direction": "BUY",
                "entry": 2000, "stop": 1990, "target1": 2015,
                "candle_time": "2026-01-01T12:00:00Z"}
        for field in ("entry", "stop", "target1"):
            signal = dict(base)
            signal[field] = 0
            with self.subTest(field=field):
                self.assertEqual(signal_lifecycle(signal, now)["status"], "REJECTED")

    def test_signal_lifecycle_rejects_duplicate(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        signal = {"symbol": "XAUUSD", "timeframe": "M15", "direction": "BUY",
                  "entry": 2000, "stop": 1990, "target1": 2015,
                  "candle_time": "2026-01-01T12:00:00Z"}
        signal_id = signal_lifecycle(signal, now)["signal_id"]
        result = signal_lifecycle(signal, now, [signal_id])
        self.assertEqual(result["status"], "DUPLICATE")

    def test_signal_lifecycle_expires_old_signal(self):
        now = datetime(2026, 1, 1, 13, 0, tzinfo=timezone.utc)
        signal = {"symbol": "XAUUSD", "timeframe": "M15", "direction": "BUY",
                  "entry": 2000, "stop": 1990, "target1": 2015,
                  "candle_time": "2026-01-01T12:00:00Z"}
        self.assertEqual(signal_lifecycle(signal, now)["status"], "EXPIRED")

    def test_signal_lifecycle_rejects_naive_candle_timestamp(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        signal = {"symbol": "XAUUSD", "timeframe": "M15", "direction": "BUY",
                  "entry": 2000, "stop": 1990, "target1": 2015,
                  "candle_time": "2026-01-01 12:00:00"}
        result = signal_lifecycle(signal, now)
        self.assertEqual(result["status"], "REJECTED")
        self.assertIn("must include a timezone", result["reason"])

    def test_signal_lifecycle_rejects_non_xauusd(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        signal = {"symbol": "EURUSD", "timeframe": "M15", "direction": "BUY",
                  "entry": 1.1, "stop": 1.0, "target1": 1.2,
                  "candle_time": "2026-01-01T12:00:00Z"}
        self.assertEqual(signal_lifecycle(signal, now)["status"], "REJECTED")

    def test_setup_engine_requires_all_three_timeframes(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        result = analyze_xauusd_setup({"M5": []}, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("M5, M15 and H1", result["reason"])

    def test_setup_engine_waits_for_sufficient_closed_history(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        candles = [Candle(str(i), 2000, 2001, 1999, 2000) for i in range(20)]
        result = analyze_xauusd_setup({"M5": candles, "M15": candles, "H1": candles}, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("Insufficient closed", result["reason"])

    def test_setup_engine_rejects_mixed_higher_timeframe_bias(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        candles = [Candle(str(i), 2000, 2001, 1999, 2000) for i in range(25)]
        result = analyze_xauusd_setup({"M5": candles, "M15": candles, "H1": candles}, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("price/EMA20 slope alignment", result["reason"])

    def test_setup_engine_builds_candidate_after_confirmed_bullish_sweep(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        higher = []
        for i in range(30):
            close = 2000 + i * 0.3
            higher.append(Candle(f"h{i}", close - 0.1, close + 0.5,
                                 close - 0.5, close))
        m5 = []
        for i in range(30):
            stamp = datetime(2026, 1, 1, 9, 45, tzinfo=timezone.utc) + timedelta(minutes=5*i)
            low = 1995.0 if i == 25 else 1999.0
            high = 2001.0
            close = 2000.0
            if i == 29:
                low, high, close = 1994.5, 2002.0, 2001.0
            m5.append(Candle(stamp.isoformat(), 2000.0, high, low, close))
        direct_sweeps = detect_liquidity_sweeps(m5, max(atr(m5) * 0.15, 0.01))
        self.assertTrue(any(x["kind"] == "SELL_SIDE_SWEEP" and x["time"] == m5[-1].time
                            for x in direct_sweeps), direct_sweeps)
        result = analyze_xauusd_setup({"M5": m5, "M15": higher, "H1": higher}, now)
        self.assertEqual(result["status"], "CANDIDATE", result)
        self.assertEqual(result["direction"], "BUY")
        self.assertEqual(result["trigger"]["kind"], "SELL_SIDE_SWEEP")
        self.assertLessEqual(result["risk_gate"]["risk_points"], 11.0)
        # BUY stop must sit beyond the actual sell-side sweep wick, not an
        # unrelated older swing selected only because it is nearby.
        self.assertLess(result["signal"]["stop"], result["trigger"]["extreme"])

    def test_twelvedata_adapter_requires_all_intervals(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        result = analyze_twelvedata_payloads({"M5": []}, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("M15", result["reason"])

    def test_twelvedata_adapter_excludes_forming_candles(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        raw = [{"datetime": f"2026-01-01T12:{i:02d}:00Z",
                "open": 2000, "high": 2001, "low": 1999, "close": 2000}
               for i in range(15)]
        result = analyze_twelvedata_payloads({"M5": raw, "M15": raw, "H1": raw}, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("closed M5 candles", result["reason"])

    def test_structure_snapshot_not_ready_with_short_history(self):
        result = structure_snapshot([], "M15", 1.0)
        self.assertFalse(result["ready"])



class Friday2StateTests(unittest.TestCase):
    def test_missing_state_starts_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            state = load_state(Path(folder) / "missing.json")
            self.assertEqual(state, empty_state())

    def test_record_signal_persists_and_detects_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            now = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
            first = record_signal(path, "0123456789abcdef", now)
            second = record_signal(path, "0123456789abcdef", now)
            self.assertEqual(first["status"], "RECORDED")
            self.assertEqual(second["status"], "DUPLICATE")
            self.assertEqual(len(load_state(path)["seen_signals"]), 1)

    def test_signal_ids_are_validated(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                record_signal(Path(folder) / "state.json", "not-a-signal")

    def test_naive_timestamp_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                record_signal(Path(folder) / "state.json", "0123456789abcdef",
                              datetime(2026, 12, 31, 8, 0))

    def test_corrupt_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                record_signal(path, "0123456789abcdef")
            self.assertEqual(path.read_text(encoding="utf-8"), "{broken")

    def test_save_rejects_invalid_state_without_replacing_previous(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            save_state(path, empty_state())
            with self.assertRaises(ValueError):
                save_state(path, {"schema_version": 99, "seen_signals": []})
            self.assertEqual(load_state(path), empty_state())

    def test_history_is_bounded_to_latest_500_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            state = empty_state()
            state["seen_signals"] = [
                {"signal_id": f"{i:016x}", "recorded_at": "2026-12-31T08:00:00+00:00"}
                for i in range(500)
            ]
            save_state(path, state)
            result = record_signal(path, "ffffffffffffffff")
            saved = load_state(path)["seen_signals"]
            self.assertEqual(result["stored_count"], 500)
            self.assertEqual(saved[0]["signal_id"], "0000000000000001")
            self.assertEqual(saved[-1]["signal_id"], "ffffffffffffffff")


    def test_setup_rejects_bullish_sweep_with_bearish_trigger_candle(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        higher = []
        for i in range(30):
            close = 2000 + i * 0.3
            higher.append(Candle(f"h{i}", close - 0.1, close + 0.5,
                                 close - 0.5, close))
        m5 = []
        for i in range(30):
            stamp = datetime(2026, 1, 1, 9, 45, tzinfo=timezone.utc) + timedelta(minutes=5*i)
            low, high, close, open_price = 1999.0, 2001.0, 2000.0, 2000.0
            if i == 25:
                low = 1995.0
            if i == 29:
                low, high, close, open_price = 1994.5, 2002.0, 2001.0, 2002.0
            m5.append(Candle(stamp.isoformat(), open_price, high, low, close))
        result = analyze_xauusd_setup({"M5": m5, "M15": higher, "H1": higher}, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("Bullish trigger candle", result["reason"])


    def test_setup_rejects_thin_body_sweep_without_displacement(self):
        now = datetime(2026, 1, 1, 12, 15, tzinfo=timezone.utc)
        higher = []
        for i in range(30):
            close = 2000 + i * 0.3
            higher.append(Candle(f"h{i}", close - 0.1, close + 0.5,
                                 close - 0.5, close))
        m5 = []
        for i in range(30):
            stamp = datetime(2026, 1, 1, 9, 45, tzinfo=timezone.utc) + timedelta(minutes=5*i)
            low, high, close, open_price = 1999.0, 2001.0, 2000.0, 2000.0
            if i == 25:
                low = 1995.0
            if i == 29:
                low, high, close, open_price = 1994.5, 2002.0, 2001.0, 2000.95
            m5.append(Candle(stamp.isoformat(), open_price, high, low, close))
        result = analyze_xauusd_setup({"M5": m5, "M15": higher, "H1": higher}, now)
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("displacement", result["reason"].lower())


    def test_monitor_position_rejects_boolean_and_nonpositive_levels(self):
        base = {"entry": 2000, "stop": 1990, "target1": 2015, "target2": 2020}
        for field, invalid in (
            ("entry", True), ("stop", False), ("target1", 0),
            ("target2", -1),
        ):
            levels = dict(base)
            levels[field] = invalid
            with self.subTest(field=field, invalid=invalid):
                result = monitor_position(
                    "BUY", levels["entry"], levels["stop"],
                    levels["target1"], levels["target2"],
                    [Candle("t", 2000, 2005, 1995, 2001)],
                )
                self.assertEqual(result["status"], "WAIT")
                self.assertFalse(result["partial_profit"])
                self.assertFalse(result["reversal_risk"])

    def test_monitor_position_rejects_invalid_monitor_state(self):
        candle = [Candle("t", 2000, 2005, 1995, 2001)]
        bad_partial = monitor_position(
            "BUY", 2000, 1990, 2015, 2020, candle, partial_taken=1
        )
        bad_zones = monitor_position(
            "BUY", 2000, 1990, 2015, 2020, candle, opposing_zones=["not-a-zone"]
        )
        self.assertEqual(bad_partial["status"], "WAIT")
        self.assertEqual(bad_zones["status"], "WAIT")


if __name__ == "__main__":
    unittest.main()
