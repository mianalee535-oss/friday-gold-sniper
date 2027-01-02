"""Causal replay tests for MARKET RADAR."""
import unittest
from datetime import datetime, timedelta, timezone

from friday2_core import Candle
from friday2_market_radar import scan_market_events
from friday2_market_radar_replay import replay_market_radar


def make_candles(rows):
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    return [Candle((start + timedelta(minutes=5*i)).isoformat(), *row)
            for i, row in enumerate(rows)]


def make_level():
    return {"price": 100, "kind": "BUY_SIDE", "source": "FIXTURE",
            "formed_at": "2026-12-31T00:00:00+00:00",
            "provenance": "synthetic", "active": True}


class MarketRadarReplayTests(unittest.TestCase):
    def test_replay_labels_excursion_without_trade_claim(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)]
        rows += [(99, 100, 97, 98)] * 4
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=3)
        self.assertEqual(result["status"], "REPLAYED")
        self.assertGreater(result["event_count"], 0)
        self.assertFalse(result["trade_metrics_available"])
        self.assertTrue(all(e["label_type"] == "EXCURSION_ONLY_NOT_TRADE_OUTCOME"
                            for e in result["events"]))
        self.assertEqual(result["transition_sequences"]["status"], "READY")
        self.assertIn("SWEEP_ONLY", result["transition_summary"])
        self.assertEqual(result["event_lifecycle"]["status"], "READY")
        self.assertFalse(result["event_lifecycle"]["actionable"])
        self.assertEqual(result["framework_intelligence"]["status"], "READY")
        self.assertEqual(result["framework_intelligence"]["alignment"], "INSUFFICIENT")

    def test_bounded_window_is_equivalent_to_full_causal_prefix(self):
        rows = [(100, 101, 99, 100), (100, 102, 99, 101),
                (101, 103, 100, 102), (102, 104, 101, 103),
                (103, 106, 102, 105), (105, 107, 104, 106),
                (106, 108, 105, 107), (107, 109, 106, 108),
                (108, 111, 107, 110), (110, 112, 109, 111),
                (111, 113, 110, 112), (112, 114, 111, 113)]
        candles = make_candles(rows)
        levels = [make_level()]
        for index in range(4, len(candles)):
            full_prefix = scan_market_events(candles[:index + 1], levels)
            bounded_window = scan_market_events(candles[index - 4:index + 1], levels)
            self.assertEqual(full_prefix["status"], bounded_window["status"])
            self.assertEqual(full_prefix["events"], bounded_window["events"])
            self.assertEqual(full_prefix["diagnostics"], bounded_window["diagnostics"])

    def test_future_mutation_does_not_change_event_features(self):
        prefix = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)]
        rows_a = prefix + [(99, 100, 97, 98)] * 4
        rows_b = prefix + [(110, 115, 109, 114)] * 4
        a = replay_market_radar(make_candles(rows_a), [make_level()], horizon=3)
        b = replay_market_radar(make_candles(rows_b), [make_level()], horizon=3)
        features_a = [(e["event_id"], e["evidence"], e["interpretation"]) for e in a["events"] if e["decision_index"] <= 8]
        features_b = [(e["event_id"], e["evidence"], e["interpretation"]) for e in b["events"] if e["decision_index"] <= 8]
        self.assertEqual(features_a, features_b)

    def test_level_is_not_used_by_replay_before_its_formation_time(self):
        rows = [(100, 101, 99, 100)] * 14
        data = make_candles(rows)
        level = make_level()
        level["price"] = 100.5
        level["formed_at"] = data[8].time
        result = replay_market_radar(data, [level], horizon=3)
        self.assertEqual(result["status"], "REPLAYED")
        sweep_events = [event for event in result["events"]
                        if event["event_type"] == "BUY_SIDE_SWEEP_REJECTION"]
        self.assertTrue(sweep_events)
        self.assertTrue(all(event["decision_index"] > 8
                            for event in sweep_events))
        self.assertTrue(all(event["time"] > data[8].time
                            for event in sweep_events))

    def test_replay_retires_level_after_confirmed_close_through(self):
        rows = [(100, 101, 99, 100)] * 4
        rows += [(100, 101, 99, 100),
                 (100.4, 101.1, 100.2, 100.8),
                 (100, 101, 99, 100),
                 (100, 101, 99, 100),
                 (100, 101, 99, 100)]
        data = make_candles(rows)
        level = make_level()
        level["price"] = 100.5
        result = replay_market_radar(data, [level], horizon=2)
        self.assertEqual(result["status"], "REPLAYED")
        sweeps = [event for event in result["events"]
                  if event["event_type"] == "BUY_SIDE_SWEEP_REJECTION"]
        breaks = [event for event in result["events"]
                  if event["event_type"] == "BUY_SIDE_BREAK_ACCEPTANCE_CANDIDATE"]
        self.assertEqual([event["decision_index"] for event in sweeps], [4])
        self.assertEqual([event["decision_index"] for event in breaks], [5])

    def test_two_close_confirmation_resets_after_intervening_close(self):
        rows = [(100, 101, 99, 100)] * 5
        rows += [
            (100.4, 101.1, 100.2, 100.8),  # first close above
            (100, 100.4, 99.5, 100),       # reset: close back below
            (100.4, 101.1, 100.2, 100.8),  # first close above again
            (100.6, 101.2, 100.4, 101),    # second consecutive close: retire
            (101, 101.5, 100.8, 101.1),
            (101, 101.3, 99.8, 100),       # would sweep the old level if active
        ]
        data = make_candles(rows)
        level = make_level()
        level["price"] = 100.5
        result = replay_market_radar(
            data, [level], horizon=1, confirmation_closes=2)
        self.assertEqual(result["status"], "REPLAYED")
        breaks = [event["decision_index"] for event in result["events"]
                  if event["event_type"] == "BUY_SIDE_BREAK_ACCEPTANCE_CANDIDATE"]
        sweeps = [event["decision_index"] for event in result["events"]
                  if event["event_type"] == "BUY_SIDE_SWEEP_REJECTION"]
        self.assertEqual(breaks, [5, 7])
        self.assertNotIn(9, sweeps)

    def test_replay_confirmation_closes_must_be_positive_integer(self):
        rows = make_candles([(100, 101, 99, 100)] * 12)
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    replay_market_radar(rows, [make_level()], horizon=2,
                                        confirmation_closes=value)

    def test_future_changes_excursion_labels_only(self):
        prefix = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)]
        a = replay_market_radar(make_candles(prefix + [(99, 100, 97, 98)] * 4),
                                [make_level()], horizon=3)
        b = replay_market_radar(make_candles(prefix + [(110, 115, 109, 114)] * 4),
                                [make_level()], horizon=3)
        self.assertNotEqual(
            [e["directional_mfe_points"] for e in a["events"]],
            [e["directional_mfe_points"] for e in b["events"]])

    def test_insufficient_history_fails_closed(self):
        result = replay_market_radar(make_candles([(100, 101, 99, 100)] * 10),
                                     [], horizon=6)
        self.assertEqual(result["status"], "INSUFFICIENT_HISTORY")

    def test_invalid_future_label_candle_fails_closed(self):
        rows = make_candles([(100, 101, 99, 100)] * 12)
        rows[-1] = object()
        result = replay_market_radar(rows, [], horizon=3)
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["events"], [])

    def test_out_of_order_future_label_candle_fails_closed(self):
        rows = make_candles([(100, 101, 99, 100)] * 12)
        rows[-1] = Candle(rows[-2].time, 100, 101, 99, 100)
        result = replay_market_radar(rows, [], horizon=3)
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["events"], [])

    def test_invalid_horizon_rejected(self):
        with self.assertRaises(ValueError):
            replay_market_radar(make_candles([(100, 101, 99, 100)] * 10),
                                [], horizon=0)

    def test_optional_gap_guard_fails_closed_on_large_archive_gap(self):
        rows = make_candles([(100, 101, 99, 100)] * 14)
        shifted = []
        for index, candle in enumerate(rows):
            stamp = datetime.fromisoformat(candle.time)
            if index >= 7:
                stamp += timedelta(hours=1)
            shifted.append(type(candle)(stamp.isoformat(), candle.open,
                                        candle.high, candle.low, candle.close))
        result = replay_market_radar(shifted, [make_level()], horizon=3,
                                     max_gap_seconds=600)
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertIn("gap", result["reason"].lower())
        self.assertEqual(result["gap_check"]["index"], 7)
        self.assertEqual(result["events"], [])

    def test_gap_guard_is_opt_in_for_session_aware_archives(self):
        rows = make_candles([(100, 101, 99, 100)] * 14)
        result = replay_market_radar(rows, [], horizon=3)
        self.assertEqual(result["status"], "REPLAYED")
        self.assertEqual(result["gap_check"],
                         {"enabled": False, "max_gap_seconds": None})

    def test_enabled_gap_guard_is_reported_in_replay_metadata(self):
        rows = make_candles([(100, 101, 99, 100)] * 14)
        result = replay_market_radar(rows, [], horizon=3, max_gap_seconds=600)
        self.assertEqual(result["status"], "REPLAYED")
        self.assertEqual(result["gap_check"],
                         {"enabled": True, "max_gap_seconds": 600})

    def test_invalid_gap_guard_threshold_rejected(self):
        rows = make_candles([(100, 101, 99, 100)] * 14)
        for threshold in (0, -1, float("nan"), float("inf"), True, 10**1000):
            with self.subTest(threshold=threshold):
                with self.assertRaises(ValueError):
                    replay_market_radar(rows, [], horizon=3,
                                        max_gap_seconds=threshold)

    def test_gap_guard_accepts_exact_threshold(self):
        rows = make_candles([(100, 101, 99, 100)] * 14)
        result = replay_market_radar(rows, [], horizon=3, max_gap_seconds=300)
        self.assertEqual(result["status"], "REPLAYED")
        self.assertEqual(result["gap_check"]["max_gap_seconds"], 300)

    def test_gap_guard_measures_elapsed_time_across_mixed_timezone_offsets(self):
        rows = make_candles([(100, 101, 99, 100)] * 14)
        shifted = []
        plus_five = timezone(timedelta(hours=5))
        for index, candle in enumerate(rows):
            stamp = datetime.fromisoformat(candle.time)
            if index % 2:
                stamp = stamp.astimezone(plus_five)
            shifted.append(type(candle)(stamp.isoformat(), candle.open,
                                        candle.high, candle.low, candle.close))
        result = replay_market_radar(shifted, [], horizon=3, max_gap_seconds=300)
        self.assertEqual(result["status"], "REPLAYED")
        self.assertEqual(result["event_count"], 0)

    def test_overlapping_forward_horizons_are_clustered(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 8
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=3)
        self.assertEqual(result["status"], "REPLAYED")
        self.assertIn("overlap_diagnostics", result)
        self.assertFalse(result["overlap_diagnostics"]["clusters_are_independent"])
        by_index = {}
        for event in result["events"]:
            by_index.setdefault(event["decision_index"], event["overlap_cluster_id"])
        ordered = sorted(by_index)
        for left, right in zip(ordered, ordered[1:]):
            if right - left < 3:
                self.assertEqual(by_index[left], by_index[right])
        self.assertGreaterEqual(result["overlap_diagnostics"]["cluster_count"], 1)
        self.assertTrue(all("overlap_cluster_count" in item
                            for item in result["summary"].values()))

    def test_non_overlapping_forward_horizons_start_new_clusters(self):
        wide = (100, 105, 95, 100)
        narrow = (100, 100.5, 99.5, 100)
        rows = [wide] * 4 + [narrow] + [wide] * 3 + [narrow] + [wide] * 3
        result = replay_market_radar(make_candles(rows), [], horizon=3)
        compression = [event for event in result["events"]
                       if event["event_type"] == "RANGE_COMPRESSION"]
        self.assertEqual([event["decision_index"] for event in compression], [4, 8])
        self.assertNotEqual(compression[0]["overlap_cluster_id"],
                            compression[1]["overlap_cluster_id"])
        self.assertEqual(result["overlap_diagnostics"]["cluster_count"], 2)

    def test_overlap_clusters_report_exact_label_windows(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 8
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=3)
        clusters = result["overlap_diagnostics"]["clusters"]
        self.assertTrue(clusters)
        for cluster in clusters:
            self.assertLessEqual(cluster["start_decision_index"],
                                 cluster["end_decision_index"])
            self.assertEqual(cluster["event_count"], sum(
                1 for event in result["events"]
                if event["overlap_cluster_id"] == cluster["cluster_id"]))
            self.assertTrue(cluster["label_start_time"])
            self.assertTrue(cluster["label_end_time"])
        self.assertTrue(all(event["label_start_time"] and event["label_end_time"]
                            for event in result["events"]))

    def test_neutral_events_have_no_directional_excursion(self):
        result = replay_market_radar(
            make_candles([(100, 110, 90, 100)] * 8 + [(100, 100.2, 99.8, 100)] * 4), [], horizon=2)
        for event in result["events"]:
            if event["event_type"] == "RANGE_COMPRESSION":
                self.assertIsNone(event["directional_mfe_points"])


    def test_overlap_cluster_bounds_compare_instants_not_offset_strings(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 8
        data = make_candles(rows)
        plus_five = timezone(timedelta(hours=5))
        mixed = []
        for index, candle in enumerate(data):
            stamp = datetime.fromisoformat(candle.time)
            if index % 2:
                stamp = stamp.astimezone(plus_five)
            mixed.append(Candle(stamp.isoformat(), candle.open, candle.high,
                                candle.low, candle.close))
        result = replay_market_radar(mixed, [make_level()], horizon=3)
        self.assertEqual(result["status"], "REPLAYED")
        self.assertTrue(result["events"])
        parse = lambda value: datetime.fromisoformat(value.replace("Z", "+00:00"))
        for cluster in result["overlap_diagnostics"]["clusters"]:
            members = [event for event in result["events"]
                       if event["overlap_cluster_id"] == cluster["cluster_id"]]
            self.assertEqual(
                parse(cluster["label_start_time"]),
                min(parse(event["label_start_time"]) for event in members))
            self.assertEqual(
                parse(cluster["label_end_time"]),
                max(parse(event["label_end_time"]) for event in members))

    def test_replay_preserves_cross_framework_agreement_without_scoring(self):
        observations = [
            {"framework": "AUCTION", "direction": "BULLISH", "observation_id": "a1",
             "observed_at": "2027-01-01T00:40:00Z", "classification": "ABOVE_VALUE",
             "source_id": "profile-1", "provenance": "VERIFIED_PROFILE_V1", "timeframe": "M15"},
            {"framework": "STRUCTURE", "direction": "BULLISH", "observation_id": "s1",
             "observed_at": "2027-01-01T00:45:00Z", "classification": "BULLISH_BOS",
             "source_id": "ohlc-1", "provenance": "CLOSED_OHLC_V1", "timeframe": "M5"},
        ]
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 4
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=2,
                                     framework_observations=observations)
        self.assertEqual(result["framework_intelligence"]["alignment"], "ALIGNED_BULLISH")
        self.assertFalse(result["framework_intelligence"]["actionable"])
        self.assertNotIn("probability", result["framework_intelligence"])

    def test_invalid_framework_observations_fail_closed_inside_replay(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 4
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=2,
                                     framework_observations=[{"framework": "UNKNOWN"}])
        self.assertEqual(result["status"], "REPLAYED")
        self.assertEqual(result["framework_intelligence"]["status"], "UNAVAILABLE")
        self.assertFalse(result["framework_intelligence"]["actionable"])

    def test_replay_adapts_verified_auction_and_structure_reports(self):
        candles = make_candles([(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 4)
        reports = {
            "AUCTION": {"state": "VERIFIED", "direction": "BULLISH",
                        "classification": "ACCEPTED_ABOVE_VALUE", "source_id": "profile-1"},
            "STRUCTURE": {"state": "VERIFIED", "events": [
                {"index": 10, "event": "DOWNSWEEP_RECLAIM"}]},
        }
        metadata = {
            "AUCTION": {"source_status": "VERIFIED", "source_id": "profile-1",
                        "provenance": "VERIFIED_PROFILE_V1", "timeframe": "M15",
                        "observed_at": "2027-01-01T00:45:00Z"},
            "STRUCTURE": {"source_status": "VERIFIED", "source_id": "ohlc-1",
                          "provenance": "CLOSED_OHLC_V1", "timeframe": "M5"},
        }
        bars = {"STRUCTURE": [{"close_time": candle.time} for candle in candles]}
        result = replay_market_radar(candles, [make_level()], horizon=2,
            framework_reports=reports, framework_metadata=metadata, framework_bars=bars)
        self.assertEqual(result["framework_adapter"]["status"], "READY")
        self.assertEqual(result["framework_intelligence"]["alignment"], "ALIGNED_BULLISH")

    def test_replay_rejects_simultaneous_raw_and_adapted_framework_inputs(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 4
        raw = [{"framework": "AUCTION", "direction": "BULLISH",
                "observation_id": "a1", "observed_at": "2027-01-01T00:20:00Z",
                "classification": "ABOVE_VALUE", "source_id": "p1",
                "provenance": "PROFILE", "timeframe": "M15"}]
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=2,
            framework_observations=raw, framework_reports={"AUCTION": {"state": "VERIFIED"}})
        self.assertEqual(result["framework_adapter"]["status"], "UNAVAILABLE")
        self.assertEqual(result["framework_intelligence"]["status"], "UNAVAILABLE")

    def test_replay_reports_attested_framework_source_overlap(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 4
        reports = {
            "AUCTION": {"state": "VERIFIED", "direction": "BULLISH",
                        "classification": "ACCEPTED_ABOVE_VALUE", "source_id": "profile-1"},
            "STRUCTURE": {"state": "VERIFIED", "events": [
                {"index": 10, "event": "DOWNSWEEP_RECLAIM"}]},
        }
        metadata = {
            "AUCTION": {"source_status": "VERIFIED", "source_id": "profile-1",
                        "provenance": "VERIFIED_PROFILE_V1", "timeframe": "M15",
                        "observed_at": "2027-01-01T00:45:00Z"},
            "STRUCTURE": {"source_status": "VERIFIED", "source_id": "ohlc-1",
                          "provenance": "CLOSED_OHLC_V1", "timeframe": "M5"},
        }
        bars = {"STRUCTURE": [{"close_time": candle.time} for candle in make_candles(rows)]}
        registry = {
            "profile-1": {"source_status": "VERIFIED", "source_family": "profile",
                          "input_ids": ["gold-m5-session-1"]},
            "ohlc-1": {"source_status": "VERIFIED", "source_family": "ohlc",
                       "input_ids": ["gold-m5-session-1"]},
        }
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=2,
            framework_reports=reports, framework_metadata=metadata,
            framework_bars=bars, framework_source_registry=registry)
        self.assertEqual(result["framework_source_audit"]["status"], "READY")
        self.assertEqual(len(result["framework_source_audit"]["overlap_pairs"]), 1)

    def test_source_audit_fails_closed_when_framework_reports_unavailable(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 4
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=2,
            framework_reports={"AUCTION": {"state": "UNAVAILABLE"}},
            framework_metadata={"AUCTION": {"source_status": "VERIFIED",
                "source_id": "p", "provenance": "P1", "timeframe": "M15"}},
            framework_source_registry={})
        self.assertEqual(result["framework_source_audit"]["status"], "UNAVAILABLE")
        self.assertIsNone(result["framework_source_audit"]["independent_source_groups"])

    def test_regime_conditioned_validation_requires_both_inputs(self):
        rows = [(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 8
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=2,
                                     framework_timeframe="M5")
        self.assertEqual(result["regime_conditioned_framework_validation"]["status"],
                         "UNAVAILABLE")
        self.assertTrue(result["regime_conditioned_framework_validation"]["research_only"])




    def test_replay_integrates_adaptive_evidence_weights_fail_closed_without_history(self):
        rows = make_candles([(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 4)
        reports = {"AUCTION": {"state": "VERIFIED", "direction": "BULLISH",
                    "classification": "ACCEPTED_ABOVE_VALUE", "source_id": "profile-1"}}
        metadata = {"AUCTION": {"source_status": "VERIFIED", "source_id": "profile-1",
                    "provenance": "VERIFIED_PROFILE_V1", "timeframe": "M15",
                    "observed_at": rows[-1].time}}
        bars = {"AUCTION": [{"close_time": candle.time} for candle in rows]}
        registry = {"profile-1": {"source_status": "VERIFIED",
            "source_family": "profile", "input_ids": ["gold-profile-session-1"]}}
        result = replay_market_radar(rows, [make_level()], horizon=2,
            framework_reports=reports, framework_metadata=metadata,
            framework_bars=bars, framework_source_registry=registry,
            adaptive_evidence_history=[], adaptive_evidence_regime="RANGING",
            adaptive_evidence_as_of=rows[-1].time)
        self.assertEqual(result["adaptive_evidence_weights"]["status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(result["adaptive_evidence_weights"]["weights"], [])
        self.assertFalse(result["adaptive_evidence_weights"]["actionable"])


    def test_replay_integrates_adaptive_weight_stability_audit(self):
        rows = make_candles([(99, 100, 98, 99)] * 8 + [(99, 101, 98, 99.2)] * 8)
        def snapshot(day, a, b):
            return {"status": "READY", "as_of": f"2027-01-0{day}T00:00:00Z",
                "regime": "TRENDING_UP", "sample_count": 20,
                "weights": [{"source_group_id": 1, "weight": a},
                            {"source_group_id": 2, "weight": b}],
                "research_only": True, "actionable": False,
                "probabilities_available": False}
        result = replay_market_radar(make_candles(rows), [make_level()], horizon=2,
            adaptive_weight_snapshots=[snapshot(1, 0.6, 0.4),
                                       snapshot(2, 0.55, 0.45),
                                       snapshot(3, 0.7, 0.3)],
            adaptive_weight_drift_tolerance=0.2)
        self.assertEqual(result["adaptive_weight_stability"]["status"], "MEASURED")
        self.assertEqual(result["adaptive_weight_stability"]["tolerance_assessment"],
                         "WITHIN_CALLER_TOLERANCE")

if __name__ == "__main__":
    unittest.main()
