import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle, Zone
from friday2_liquidity_intelligence import (analyze_liquidity_structure, _level_lifecycle, _zone_lifecycle, _protected_swing_levels)


def sample_candles(count=48, interval_minutes=5):
    rows = []
    start = datetime(2026, 10, 1, tzinfo=timezone.utc)
    for i in range(count):
        # Deterministic alternating swings with valid OHLC and a mild drift.
        center = 2000.0 + (i % 8 - 4) * 1.7 + i * 0.08
        rows.append(Candle(
            (start + timedelta(minutes=interval_minutes * i)).isoformat(),
            center - 0.25, center + 1.0 + (i % 3) * 0.15,
            center - 1.0 - (i % 4) * 0.12, center + (0.3 if i % 2 else -0.2),
        ))
    return rows


class LiquidityStructureTests(unittest.TestCase):
    def test_integrated_engine_returns_research_only_timeframe_intelligence(self):
        result = analyze_liquidity_structure({"M5": sample_candles()})
        self.assertEqual(result["status"], "READY")
        self.assertTrue(result["research_only"])
        self.assertFalse(result["actionable"])
        item = result["timeframes"]["M5"]
        self.assertEqual(item["status"], "READY")
        self.assertIn("liquidity", item)
        self.assertIn("structure", item)
        self.assertIn("protected_swings", item["structure"])
        self.assertIn("zones", item)
        self.assertIn("zone_relationships", item)
        self.assertTrue(all("fill_status" in zone and "max_fill_ratio" in zone
                            for zone in item["zones"]))
        self.assertIn("trap_hypotheses", item)

    def test_missing_or_empty_archive_fails_closed(self):
        for payload in ({}, None, {"M5": []}):
            with self.subTest(payload=payload):
                result = analyze_liquidity_structure(payload)
                self.assertEqual(result["status"], "UNAVAILABLE")
                self.assertTrue(result["research_only"])

    def test_unknown_timeframe_fails_closed(self):
        result = analyze_liquidity_structure({"M1": sample_candles()})
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_out_of_order_and_duplicate_candles_fail_closed(self):
        rows = sample_candles()
        for bad in (list(reversed(rows)), rows + [rows[-1]]):
            with self.subTest(length=len(bad)):
                self.assertEqual(analyze_liquidity_structure({"M5": bad})["status"],
                                 "UNAVAILABLE")

    def test_boolean_and_nonfinite_prices_fail_closed(self):
        rows = sample_candles()
        rows[10] = Candle(rows[10].time, True, rows[10].high,
                          rows[10].low, rows[10].close)
        self.assertEqual(analyze_liquidity_structure({"M5": rows})["status"],
                         "UNAVAILABLE")
        rows = sample_candles()
        rows[10] = Candle(rows[10].time, rows[10].open, float("inf"),
                          rows[10].low, rows[10].close)
        self.assertEqual(analyze_liquidity_structure({"M5": rows})["status"],
                         "UNAVAILABLE")

    def test_level_lifecycle_ignores_pre_confirmation_wicks(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 12, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 10, 13, 9, 10),
            Candle("2026-10-01T00:10:00+00:00", 10, 11, 9, 10),
        ]
        level = {"kind": "BUY_SIDE", "price": 11.0, "source": "TEST",
                 "timeframe": "M5", "formed_at": rows[0].time,
                 "confirmed_at": rows[2].time}
        result = _level_lifecycle(rows, level, 0.1)
        self.assertEqual(result["state"], "ACTIVE")
        self.assertIsNone(result["sweep"])

    def test_level_lifecycle_detects_wick_sweep_and_reclaim(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:10:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:15:00+00:00", 10, 12, 9.5, 10.5),
        ]
        level = {"kind": "BUY_SIDE", "price": 11.0, "source": "TEST",
                 "timeframe": "M5", "formed_at": rows[0].time,
                 "confirmed_at": rows[2].time}
        result = _level_lifecycle(rows, level, 0.1)
        self.assertEqual(result["state"], "SWEPT_RECLAIMED")
        self.assertEqual(result["sweep"]["time"], rows[3].time)

    def test_level_lifecycle_detects_accepted_close_break(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:10:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:15:00+00:00", 11.2, 12, 11, 11.8),
        ]
        level = {"kind": "BUY_SIDE", "price": 11.0, "source": "TEST",
                 "timeframe": "M5", "formed_at": rows[0].time,
                 "confirmed_at": rows[2].time}
        result = _level_lifecycle(rows, level, 0.1)
        self.assertEqual(result["state"], "BROKEN_ACCEPTED")
        self.assertIsNotNone(result["break"])

    def test_timeframe_outputs_are_independent(self):
        result = analyze_liquidity_structure({
            "M5": sample_candles(48),
            "M15": sample_candles(52, 15),
        })
        self.assertEqual(result["status"], "READY", result)
        self.assertEqual(set(result["timeframes"]), {"M5", "M15"})

    def test_invalid_timestamp_fails_closed(self):
        rows = sample_candles()
        rows[12] = Candle("not-a-time", rows[12].open, rows[12].high,
                          rows[12].low, rows[12].close)
        self.assertEqual(analyze_liquidity_structure({"M5": rows})["status"],
                         "UNAVAILABLE")

    def test_huge_integer_prices_fail_closed_without_overflow(self):
        rows = sample_candles()
        rows[9] = Candle(rows[9].time, 10 ** 1000, rows[9].high,
                         rows[9].low, rows[9].close)
        self.assertEqual(analyze_liquidity_structure({"M5": rows})["status"],
                         "UNAVAILABLE")

    def test_non_string_timestamp_fails_closed(self):
        rows = sample_candles()
        rows[9] = Candle(123, rows[9].open, rows[9].high,
                         rows[9].low, rows[9].close)
        self.assertEqual(analyze_liquidity_structure({"M5": rows})["status"],
                         "UNAVAILABLE")

    def test_prior_day_high_and_low_are_mapped_only_when_prior_day_exists(self):
        from datetime import datetime, timedelta, timezone
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        rows = []
        for i in range(40):
            stamp = start + timedelta(minutes=5 * i + (24 * 60 if i >= 20 else 0))
            center = 2000 + (i % 6 - 3) * 1.2
            rows.append(Candle(stamp.isoformat(), center - 0.2,
                               center + 1.0, center - 1.0, center + 0.1))
        result = analyze_liquidity_structure({"M5": rows})
        sources = {level["source"] for level in result["timeframes"]["M5"]["liquidity"]["levels"]}
        self.assertIn("PREVIOUS_UTC_DAY_HIGH", sources)
        self.assertIn("PREVIOUS_UTC_DAY_LOW", sources)

    def test_one_atr_unready_timeframe_blocks_partial_top_level_ready(self):
        result = analyze_liquidity_structure({
            "M5": sample_candles(48),
            "H1": sample_candles(12, 60),
        })
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertFalse(result["actionable"])
        self.assertIn("partial alignment is not asserted", result["reason"])

    def test_all_supported_timeframes_are_kept_separate(self):
        result = analyze_liquidity_structure({
            "M5": sample_candles(48),
            "M15": sample_candles(48, 15),
            "H1": sample_candles(48, 60),
            "H4": sample_candles(48, 240),
        })
        self.assertEqual(result["status"], "READY")
        self.assertEqual(set(result["timeframes"]), {"M5", "M15", "H1", "H4"})
        self.assertTrue(all(x["status"] == "READY" for x in result["timeframes"].values()))

    def test_timeframe_spacing_mismatch_fails_closed(self):
        result = analyze_liquidity_structure({"M15": sample_candles(48, 5)})
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertIn("timeframe-misaligned", result["reason"])

    def test_eqh_cluster_lifecycle_begins_after_last_swing_confirmation(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        rows = []
        for i in range(15):
            high = 15.0 if i in (4, 10) else (16.0 if i == 13 else 11.0)
            close = 14.5 if i == 13 else 10.0
            rows.append(Candle((start + timedelta(minutes=5 * i)).isoformat(),
                               10.0, high, 9.0, close))
        result = analyze_liquidity_structure({"M5": rows})
        eqh = [level for level in result["timeframes"]["M5"]["liquidity"]["levels"]
               if level["source"] == "EQH_CLUSTER" and abs(level["price"] - 15.0) < 0.01]
        self.assertTrue(eqh)
        self.assertEqual(eqh[0]["confirmed_at"], rows[12].time)
        self.assertEqual(eqh[0]["state"], "SWEPT_RECLAIMED")

    def test_zone_lifecycle_tracks_mitigation_then_invalidation(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 9.5, 11, 9.4, 10.5),
            Candle("2026-10-01T00:10:00+00:00", 9.5, 10, 8.5, 8.8),
        ]
        zone = Zone("BULL_FVG", 9.0, 10.0, "M5", rows[0].time,
                    confirmed_at=rows[0].time)
        result = _zone_lifecycle(rows, zone)
        self.assertEqual(result["state"], "INVALIDATED")
        self.assertEqual(result["first_mitigation"], rows[1].time)

    def test_zone_lifecycle_ignores_future_detector_invalidation_and_replays_prefix(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 9.5, 11, 9.4, 10.5),
            Candle("2026-10-01T00:10:00+00:00", 8.8, 9.0, 8.5, 8.7),
        ]
        # Upstream detector inspected the full series and marked this zone
        # invalidated. Prefix replay must still reconstruct its earlier state.
        zone = Zone("BULL_FVG", 9.0, 10.0, "M5", rows[0].time,
                    invalidated=True, touches=99, confirmed_at=rows[0].time)
        prefix = _zone_lifecycle(rows[:2], zone)
        self.assertEqual(prefix["state"], "MITIGATED")
        self.assertFalse(prefix["invalidated"])
        self.assertEqual(prefix["touches"], 1)
        self.assertEqual(prefix["first_mitigation"], rows[1].time)
        full = _zone_lifecycle(rows, zone)
        self.assertEqual(full["state"], "INVALIDATED")
        self.assertTrue(full["invalidated"])
        self.assertEqual(full["first_mitigation"], rows[1].time)
        self.assertEqual(full["touches"], 2)

    def test_multi_timeframe_alignment_requires_two_non_neutral_timeframes(self):
        from friday2_liquidity_intelligence import _multi_timeframe_alignment
        single = _multi_timeframe_alignment({
            "M5": {"status": "READY", "structure": {"prior_direction": "BULLISH"}}
        })
        self.assertEqual(single["status"], "INSUFFICIENT")
        aligned = _multi_timeframe_alignment({
            "M5": {"status": "READY", "structure": {"prior_direction": "BULLISH"}},
            "H1": {"status": "READY", "structure": {"prior_direction": "BULLISH"}},
        })
        self.assertEqual(aligned["status"], "ALIGNED")
        self.assertEqual(aligned["bias"], "BULLISH")
        mixed = _multi_timeframe_alignment({
            "M5": {"status": "READY", "structure": {"prior_direction": "BULLISH"}},
            "H1": {"status": "READY", "structure": {"prior_direction": "BEARISH"}},
        })
        self.assertEqual(mixed["status"], "DISAGREEMENT")
        self.assertEqual(mixed["bias"], "MIXED")

    def test_structure_break_classification_distinguishes_bos_choch_and_neutral(self):
        from friday2_liquidity_intelligence import _structure_break_kind
        self.assertEqual(_structure_break_kind("BULLISH", "BEARISH"), "BULLISH_CHOCH")
        self.assertEqual(_structure_break_kind("BULLISH", "BULLISH"), "BULLISH_BOS")
        self.assertEqual(_structure_break_kind("BULLISH", "NEUTRAL"), "BULLISH_STRUCTURE_BREAK")
        self.assertEqual(_structure_break_kind("BEARISH", "BULLISH"), "BEARISH_CHOCH")
        self.assertEqual(_structure_break_kind("BEARISH", "BEARISH"), "BEARISH_BOS")
        self.assertEqual(_structure_break_kind("BEARISH", "NEUTRAL"), "BEARISH_STRUCTURE_BREAK")

    def test_close_beyond_latest_confirmed_swing_emits_neutral_structure_break(self):
        start = datetime(2026, 10, 1, tzinfo=timezone.utc)
        rows = []
        for i in range(15):
            high = 15.0 if i == 8 else (16.0 if i == 14 else 11.0)
            close = 15.5 if i == 14 else 10.0
            rows.append(Candle((start + timedelta(minutes=5 * i)).isoformat(),
                               10.0, high, 9.0, close))
        result = analyze_liquidity_structure({"M5": rows})
        events = result["timeframes"]["M5"]["structure"]["events"]
        self.assertTrue(any(event["kind"] == "BULLISH_STRUCTURE_BREAK" for event in events))



    def test_zone_lifecycle_tracks_partial_fill_depth_and_touch_timestamps(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 10.2, 10.8, 9.6, 10.4),
            Candle("2026-10-01T00:10:00+00:00", 10.1, 10.6, 9.2, 10.3),
        ]
        zone = Zone("BULL_FVG", 9.0, 11.0, "M5", rows[0].time,
                    confirmed_at=rows[0].time)
        result = _zone_lifecycle(rows, zone)
        self.assertEqual(result["state"], "MITIGATED")
        self.assertEqual(result["touches"], 2)
        self.assertEqual(result["first_mitigation"], rows[1].time)
        self.assertEqual(result["last_mitigation"], rows[2].time)
        self.assertEqual(result["max_fill_ratio"], 0.9)
        self.assertFalse(result["invalidated"])
        self.assertEqual(result["lifecycle"], [{"event": "FIRST_TOUCH", "time": rows[1].time}])

    def test_bearish_zone_fill_is_measured_from_its_proximal_edge(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 10.5, 11.4, 10.2, 11.0),
        ]
        zone = Zone("BEAR_OB", 10.0, 12.0, "M5", rows[0].time,
                    confirmed_at=rows[0].time)
        result = _zone_lifecycle(rows, zone)
        self.assertEqual(result["max_fill_ratio"], 0.7)
        self.assertEqual(result["state"], "MITIGATED")

    def test_zone_invalidation_records_first_break_time(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 8.8, 9.5, 8.5, 8.7),
        ]
        zone = Zone("BULL_OB", 9.0, 10.0, "M5", rows[0].time,
                    confirmed_at=rows[0].time)
        result = _zone_lifecycle(rows, zone)
        self.assertEqual(result["state"], "INVALIDATED")
        self.assertEqual(result["invalidation_time"], rows[1].time)
        self.assertTrue(result["invalidated"])


    def test_zone_fill_status_distinguishes_untouched_partial_full_and_invalidated(self):
        base = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 10, 10.5, 9.5, 10.2),
        ]
        zone = Zone("BULL_FVG", 9.0, 11.0, "M5", base[0].time,
                    confirmed_at=base[0].time)
        untouched = _zone_lifecycle(base[:1], zone)
        partial = _zone_lifecycle(base, zone)
        full_rows = base + [
            Candle("2026-10-01T00:10:00+00:00", 9.0, 11.0, 8.9, 10.0)
        ]
        full = _zone_lifecycle(full_rows, zone)
        invalid_rows = base + [
            Candle("2026-10-01T00:10:00+00:00", 8.8, 9.0, 8.5, 8.7)
        ]
        invalid = _zone_lifecycle(invalid_rows, zone)
        self.assertEqual(untouched["fill_status"], "UNTOUCHED")
        self.assertEqual(untouched["bars_since_confirmation"], 0)
        self.assertEqual(partial["fill_status"], "PARTIALLY_FILLED")
        self.assertEqual(partial["bars_since_confirmation"], 1)
        self.assertEqual(full["fill_status"], "FULLY_PENETRATED")
        self.assertEqual(invalid["fill_status"], "INVALIDATED")


    def test_zone_relationships_detect_directional_confluence_and_conflict(self):
        from friday2_liquidity_intelligence import _zone_relationships
        zones = [
            {"kind": "DEMAND", "low": 10.0, "high": 12.0, "state": "ACTIVE"},
            {"kind": "BULL_FVG", "low": 11.0, "high": 13.0, "state": "MITIGATED"},
            {"kind": "SUPPLY", "low": 11.5, "high": 14.0, "state": "ACTIVE"},
            {"kind": "BULL_OB", "low": 20.0, "high": 21.0, "state": "INVALIDATED"},
        ]
        result = _zone_relationships(zones)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0]["relationship"], "BULLISH_CONFLUENCE")
        self.assertEqual(result[0]["overlap_low"], 11.0)
        self.assertEqual(result[0]["overlap_high"], 12.0)
        self.assertEqual(result[1]["relationship"], "DIRECTIONAL_CONFLICT")
        self.assertGreater(result[0]["overlap_ratio"], 0)
        self.assertTrue(all(item["right_zone_index"] != 3 for item in result))

    def test_zone_relationships_ignore_touching_edges_without_price_overlap(self):
        from friday2_liquidity_intelligence import _zone_relationships
        zones = [
            {"kind": "DEMAND", "low": 10.0, "high": 11.0, "state": "ACTIVE"},
            {"kind": "BULL_OB", "low": 11.0, "high": 12.0, "state": "ACTIVE"},
        ]
        self.assertEqual(_zone_relationships(zones), [])


    def test_level_lifecycle_marks_later_close_back_through_as_failed_break(self):
        rows = [
            Candle("2026-10-01T00:00:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:05:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:10:00+00:00", 10, 11, 9, 10),
            Candle("2026-10-01T00:15:00+00:00", 11.2, 12, 11, 11.8),
            Candle("2026-10-01T00:20:00+00:00", 11.1, 11.4, 10.5, 10.8),
        ]
        level = {"kind": "BUY_SIDE", "price": 11.0, "source": "TEST",
                 "timeframe": "M5", "formed_at": rows[0].time,
                 "confirmed_at": rows[2].time}
        result = _level_lifecycle(rows, level, 0.1)
        self.assertEqual(result["state"], "BREAK_RECLAIMED")
        self.assertEqual(result["break"]["time"], rows[3].time)
        self.assertEqual(result["break"]["reclaimed_at"], rows[4].time)
        self.assertEqual(result["break"]["outcome"], "FAILED_BREAK_RECLAIMED")

    def test_protected_swing_is_latest_confirmed_higher_low_before_higher_high(self):
        rows = sample_candles(20)
        highs = [(4, 15.0), (10, 17.0)]
        lows = [(2, 9.0), (7, 11.0), (13, 12.0)]
        result = _protected_swing_levels(highs, lows, rows, "BULLISH")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["protected_low"]["price"], 11.0)
        self.assertEqual(result["protected_low"]["formed_at"], rows[7].time)
        self.assertEqual(result["protected_low"]["confirmed_at"], rows[9].time)
        self.assertIsNone(result["protected_high"])

    def test_protected_swing_is_latest_confirmed_lower_high_before_lower_low(self):
        rows = sample_candles(20)
        highs = [(2, 20.0), (7, 18.0), (13, 17.0)]
        lows = [(4, 15.0), (10, 13.0)]
        result = _protected_swing_levels(highs, lows, rows, "BEARISH")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["protected_high"]["price"], 18.0)
        self.assertEqual(result["protected_high"]["formed_at"], rows[7].time)
        self.assertEqual(result["protected_high"]["confirmed_at"], rows[9].time)
        self.assertIsNone(result["protected_low"])

    def test_neutral_or_unpaired_structure_has_no_protected_swing(self):
        rows = sample_candles(20)
        neutral = _protected_swing_levels([(4, 15.0)], [(2, 9.0)], rows, "NEUTRAL")
        unpaired = _protected_swing_levels([(4, 15.0)], [(7, 9.0)], rows, "BULLISH")
        self.assertEqual(neutral["status"], "UNAVAILABLE")
        self.assertIsNone(neutral["protected_low"])
        self.assertEqual(unpaired["status"], "UNAVAILABLE")
        self.assertIsNone(unpaired["protected_low"])


if __name__ == "__main__":
    unittest.main()
