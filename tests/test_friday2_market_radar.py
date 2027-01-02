"""Tests for the independent MARKET RADAR event-observation slice."""
import unittest
from datetime import datetime, timedelta, timezone
from friday2_core import Candle
from friday2_market_radar import apply_swing_level_lifecycle, map_confirmed_swing_levels, scan_market_events, scan_market_events_with_mapped_levels

def candles(rows):
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    return [Candle((start + timedelta(minutes=5*i)).isoformat(), *r)
            for i, r in enumerate(rows)]

def level(price=100, kind="BUY_SIDE", formed_at="2026-12-31T00:00:00+00:00"):
    return {"price": price, "kind": kind, "source": "TEST_LEVEL",
            "formed_at": formed_at, "provenance": "synthetic-test-fixture",
            "active": True}

class MarketRadarTests(unittest.TestCase):
    def test_confirmed_swing_high_uses_confirmation_time(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (102,103,100,101), (101,102,99,100)]
        out = map_confirmed_swing_levels(candles(rows), left_bars=2, right_bars=2)
        highs = [item for item in out["levels"] if item["kind"] == "BUY_SIDE"]
        self.assertEqual(len(highs), 1)
        self.assertEqual(highs[0]["price"], 105.0)
        self.assertEqual(highs[0]["pivot_time"], candles(rows)[2].time)
        self.assertEqual(highs[0]["formed_at"], candles(rows)[4].time)

    def test_swing_level_formation_is_never_backdated_before_confirmation(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (102,103,100,101), (101,102,99,100), (100,101,98,99)]
        data = candles(rows)
        mapped = map_confirmed_swing_levels(data, left_bars=2, right_bars=2)
        high = next(item for item in mapped["levels"]
                    if item["kind"] == "BUY_SIDE" and item["price"] == 105.0)
        self.assertEqual(high["formed_at"], data[4].time)
        self.assertEqual(high["pivot_time"], data[2].time)
        before_confirmation = map_confirmed_swing_levels(
            data[:4], left_bars=2, right_bars=2)
        self.assertEqual(before_confirmation["status"], "UNAVAILABLE")
        self.assertFalse(any(item["price"] == 105.0
                             for item in before_confirmation["levels"]))

    def test_integrated_scan_does_not_retroactively_emit_unconfirmed_swing(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (102,103,100,101)]
        early = scan_market_events_with_mapped_levels(candles(rows))
        self.assertEqual(early["status"], "UNAVAILABLE")
        self.assertEqual(early["events"], [])
        confirmed_rows = rows + [(101,102,99,100)]
        confirmed = scan_market_events_with_mapped_levels(candles(confirmed_rows))
        self.assertEqual(confirmed["level_mapping"]["status"], "MAPPED")
        self.assertEqual(confirmed["level_mapping"]["as_of"], candles(confirmed_rows)[-1].time)
        self.assertTrue(all(event["time"] == candles(confirmed_rows)[-1].time
                            for event in confirmed["events"]))
        self.assertTrue(confirmed["research_only"])
        self.assertFalse(confirmed["actionable"])

    def test_swing_level_not_emitted_before_right_side_confirmation(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (104,103,100,101)]
        out = map_confirmed_swing_levels(candles(rows), left_bars=2, right_bars=2)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["levels"], [])

    def test_swing_mapper_rejects_invalid_chronology(self):
        rows = candles([(100,101,99,100)]*5)
        rows[-1] = Candle(rows[-2].time, 100,101,99,100)
        out = map_confirmed_swing_levels(rows)
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_swing_mapper_rejects_timestamp_outside_utc_range(self):
        rows = candles([(100,101,99,100)]*5)
        rows[0] = Candle("0001-01-01T00:00:00+14:00", 100,101,99,100)
        out = map_confirmed_swing_levels(rows)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["levels"], [])

    def test_swing_mapper_is_non_actionable(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (102,103,100,101), (101,102,99,100)]
        out = map_confirmed_swing_levels(candles(rows))
        self.assertTrue(out["research_only"])
        self.assertFalse(out["actionable"])

    def test_integrated_scan_uses_confirmed_level_only_on_later_candle(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (102,103,100,101), (101,102,99,100), (100,101,99,100)]
        out = scan_market_events_with_mapped_levels(candles(rows))
        self.assertEqual(out["level_mapping"]["status"], "MAPPED")
        self.assertEqual(out["level_mapping"]["level_count"], 1)
        self.assertEqual(out["valid_level_count"], 1)
        self.assertEqual(out["as_of"], candles(rows)[-1].time)
        self.assertTrue(out["research_only"])
        self.assertFalse(out["actionable"])
        self.assertEqual(out["level_lifecycle"]["status"], "EVALUATED")
        self.assertGreaterEqual(out["level_lifecycle"]["active_count"], 0)

    def test_integrated_scan_fails_closed_without_confirmation_history(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (102,103,100,101)]
        out = scan_market_events_with_mapped_levels(candles(rows))
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["events"], [])
        self.assertFalse(out["actionable"])

    def test_swing_level_retires_only_after_later_close_acceptance(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (102,106,101,105), (105,107,104,106)]
        data = candles(rows)
        formed_at = data[2].time
        mapped = [{"price": 105, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": formed_at, "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertEqual(out["invalidated_count"], 1)
        self.assertFalse(out["levels"][0]["active"])
        self.assertEqual(out["levels"][0]["invalidated_at"], data[4].time)

    def test_lifecycle_requires_configured_consecutive_closes(self):
        data = candles([(100,101,99,100), (100,102,99,101),
                        (101,105,100,104), (104,106,103,105.5),
                        (105.5,106,104,104.5), (104.5,107,104,106),
                        (106,108,105,107)])
        mapped = [{"price": 105, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": data[2].time, "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle(data, mapped, confirmation_closes=2)
        self.assertEqual(out["invalidated_count"], 1)
        self.assertEqual(out["levels"][0]["invalidated_at"], data[6].time)

    def test_sell_side_level_retires_after_confirmed_close_below(self):
        data = candles([(100,101,99,100), (100,102,99,101),
                        (101,105,100,104), (104,106,103,104),
                        (104,105,98,99)])
        mapped = [{"price": 100, "kind": "SELL_SIDE", "source": "TEST_SWING",
                   "formed_at": data[2].time, "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle(data, mapped, confirmation_closes=1)
        self.assertEqual(out["invalidated_count"], 1)
        self.assertEqual(out["levels"][0]["invalidation_reason"],
                         "Consecutive closed candles accepted below SELL_SIDE level")

    def test_wick_only_sweep_does_not_retire_level(self):
        rows = [(100,101,99,100), (100,102,99,101), (101,105,100,104),
                (104,106,103,104), (104,105,103,104)]
        data = candles(rows)
        mapped = [{"price": 105, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": data[2].time, "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertEqual(out["active_count"], 1)
        self.assertTrue(out["levels"][0]["active"])

    def test_swing_level_formation_bar_cannot_invalidate_itself(self):
        data = candles([(100,101,99,100), (100,102,99,101), (101,105,100,105),
                        (105,106,104,105), (105,106,104,105)])
        mapped = [{"price": 105, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": data[2].time, "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertTrue(out["levels"][0]["active"])

    def test_previously_inactive_level_is_not_counted_as_newly_invalidated(self):
        data = candles([(100,101,99,100)]*5)
        mapped = [{"price": 100, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": data[0].time, "provenance": "test", "active": False,
                   "invalidated_at": data[1].time}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertEqual(out["status"], "EVALUATED")
        self.assertEqual(out["active_count"], 0)
        self.assertEqual(out["invalidated_count"], 0)
        self.assertFalse(out["levels"][0]["active"])

    def test_swing_lifecycle_rejects_empty_candle_snapshot(self):
        mapped = [{"price": 100, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": "2026-12-31T00:00:00+00:00",
                   "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle([], mapped)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["levels"], [])

    def test_swing_lifecycle_rejects_level_timestamp_outside_utc_range(self):
        data = candles([(100,101,99,100)]*5)
        mapped = [{"price": 100, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": "0001-01-01T00:00:00+14:00",
                   "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["levels"], [])

    def test_swing_lifecycle_rejects_future_formed_level(self):
        data = candles([(100,101,99,100)]*5)
        mapped = [{"price": 100, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": "2027-01-01T00:30:00+00:00",
                   "provenance": "test", "active": True}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertEqual(out["status"], "UNAVAILABLE")

    def test_swing_lifecycle_rejects_non_boolean_active_flag(self):
        data = candles([(100,101,99,100)]*5)
        mapped = [{"price": 100, "kind": "BUY_SIDE", "source": "TEST_SWING",
                   "formed_at": data[0].time, "provenance": "test",
                   "active": "false"}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("active flag", out["reason"])

    def test_swing_lifecycle_rejects_non_string_provenance(self):
        data = candles([(100,101,99,100)]*5)
        mapped = [{"price": 100, "kind": "BUY_SIDE", "source": ["TEST_SWING"],
                   "formed_at": data[0].time, "provenance": {"source": "test"},
                   "active": True}]
        out = apply_swing_level_lifecycle(data, mapped)
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("provenance", out["reason"])

    def test_proximity_event_near_mapped_level(self):
        rows = [(100,101,99,100)]*4 + [(100,101,99.9,100.1)]
        out = scan_market_events(candles(rows), [level()])
        self.assertIn("LEVEL_PROXIMITY", [e["event_type"] for e in out["events"]])

    def test_buy_side_sweep_rejection(self):
        rows = [(99,100,98,99)]*4 + [(99,101,98.8,99.2)]
        out = scan_market_events(candles(rows), [level()])
        self.assertIn("BUY_SIDE_SWEEP_REJECTION", [e["event_type"] for e in out["events"]])

    def test_sell_side_sweep_rejection(self):
        rows = [(101,102,100,101)]*4 + [(101,101.2,99,100.8)]
        out = scan_market_events(candles(rows), [level(100, "SELL_SIDE")])
        self.assertIn("SELL_SIDE_SWEEP_REJECTION", [e["event_type"] for e in out["events"]])

    def test_level_formed_at_current_close_is_not_used_on_same_candle(self):
        data = candles([(100,101,99,100)] * 5)
        current_close_level = level(100.5, formed_at=data[-1].time)
        out = scan_market_events(data, [current_close_level])
        self.assertEqual(out["valid_level_count"], 0)
        self.assertEqual(out["events"], [])

    def test_future_formed_level_is_rejected(self):
        future = "2027-01-01T00:25:00+00:00"
        out = scan_market_events(candles([(100,101,99,100)]*5), [level(100, formed_at=future)])
        self.assertEqual(out["valid_level_count"], 0)

    def test_missing_level_provenance_fails_closed(self):
        item = level()
        del item["provenance"]
        out = scan_market_events(candles([(100,101,99,100)]*5), [item])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["valid_level_count"], 0)
        self.assertEqual(out["events"], [])

    def test_malformed_level_record_fails_closed(self):
        out = scan_market_events(candles([(100,101,99,100)]*5), [object()])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertEqual(out["events"], [])

    def test_non_string_level_provenance_fails_closed(self):
        item = level()
        item["provenance"] = {"source": "untrusted"}
        out = scan_market_events(candles([(100,101,99,100)]*5), [item])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("schema", out["reason"])

    def test_non_boolean_level_active_flag_fails_closed(self):
        item = level()
        item["active"] = "false"
        out = scan_market_events(candles([(100,101,99,100)]*5), [item])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("active flag", out["reason"])

    def test_invalid_level_timestamp_fails_closed(self):
        item = level()
        item["formed_at"] = ["not", "a", "timestamp"]
        out = scan_market_events(candles([(100,101,99,100)]*5), [item])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("timestamp", out["reason"])

    def test_level_timestamp_utc_normalization_overflow_fails_closed(self):
        item = level(formed_at="0001-01-01T00:00:00+14:00")
        out = scan_market_events(candles([(100,101,99,100)]*5), [item])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("timestamp", out["reason"].lower())
        self.assertEqual(out["events"], [])

    def test_invalid_chronology_fails_closed(self):
        rows = candles([(100,101,99,100)]*5)
        rows[-1] = Candle(rows[-2].time, 100,101,99,100)
        self.assertEqual(scan_market_events(rows, [level()])["status"], "UNAVAILABLE")

    def test_invalid_ohlc_fails_closed(self):
        rows = candles([(100,101,99,100)]*4 + [(100,99,101,100)])
        self.assertEqual(scan_market_events(rows, [level()])["status"], "UNAVAILABLE")

    def test_future_append_does_not_change_prior_snapshot(self):
        rows = [(100,101,99,100)]*4 + [(100,101,99.9,100.1)]
        before = scan_market_events(candles(rows), [level()])
        after = scan_market_events(candles(rows + [(110,112,109,111)]), [level()])
        self.assertEqual(before, scan_market_events(candles(rows), [level()]))
        self.assertEqual(before["as_of"], candles(rows)[-1].time)
        self.assertNotEqual(before["as_of"], after["as_of"])

    def test_no_event_is_actionable_and_no_probability_claim(self):
        out = scan_market_events(candles([(100,101,99,100)]*5), [level()])
        self.assertTrue(out["research_only"])
        self.assertFalse(out["actionable"])
        for event in out["events"]:
            self.assertIsNone(event.get("probability"))

    def test_compression_event(self):
        rows = [(100,102,98,100)]*4 + [(100,100.2,99.8,100)]
        out = scan_market_events(candles(rows), [])
        self.assertIn("RANGE_COMPRESSION", [e["event_type"] for e in out["events"]])


    def test_malformed_timestamp_fails_closed(self):
        rows = candles([(100,101,99,100)]*5)
        rows[-1] = Candle("not-a-timestamp", 100,101,99,100)
        out = scan_market_events(rows, [level()])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("timestamp", out["reason"].lower())

    def test_numeric_level_representations_deduplicate(self):
        rows = [(100,101,99,100)]*4 + [(100,101,99.9,100.1)]
        integer_level = level(100)
        float_level = dict(integer_level, price=100.0)
        out = scan_market_events(candles(rows), [integer_level, float_level])
        self.assertEqual(out["valid_level_count"], 1)
        proximity = [event for event in out["events"]
                     if event["event_type"] == "LEVEL_PROXIMITY"]
        self.assertEqual(len(proximity), 1)

    def test_duplicate_levels_emit_one_event(self):
        rows = [(100,101,99,100)]*4 + [(100,101,99.9,100.1)]
        item = level()
        out = scan_market_events(candles(rows), [item, dict(item)])
        self.assertEqual(out["valid_level_count"], 1)
        proximity = [e for e in out["events"] if e["event_type"] == "LEVEL_PROXIMITY"]
        self.assertEqual(len(proximity), 1)

    def test_distinct_level_formation_times_have_distinct_event_ids(self):
        rows = [(100,101,99,100)]*4 + [(100,101,99.9,100.1)]
        first = level(formed_at="2026-12-30T00:00:00+00:00")
        second = level(formed_at="2026-12-31T00:00:00+00:00")
        out = scan_market_events(candles(rows), [first, second])
        proximity = [e for e in out["events"] if e["event_type"] == "LEVEL_PROXIMITY"]
        self.assertEqual(len(proximity), 2)
        self.assertEqual(len({e["event_id"] for e in proximity}), 2)

    def test_equivalent_formation_timestamp_offsets_deduplicate(self):
        rows = [(100,101,99,100)]*4 + [(100,101,99.9,100.1)]
        first = level(formed_at="2026-12-31T00:00:00+00:00")
        second = level(formed_at="2026-12-31T05:00:00+05:00")
        out = scan_market_events(candles(rows), [first, second])
        self.assertEqual(out["valid_level_count"], 1)
        proximity = [e for e in out["events"] if e["event_type"] == "LEVEL_PROXIMITY"]
        self.assertEqual(len(proximity), 1)

    def test_extreme_level_price_is_rejected_without_crash(self):
        out = scan_market_events(
            candles([(100,101,99,100)]*5), [level(price=10**1000)])
        self.assertEqual(out["valid_level_count"], 0)

    def test_malformed_candle_object_fails_closed(self):
        rows = candles([(100,101,99,100)]*4) + [object()]
        out = scan_market_events(rows, [level()])
        self.assertEqual(out["status"], "UNAVAILABLE")
        self.assertIn("OHLC", out["reason"])

if __name__ == "__main__":
    unittest.main()
