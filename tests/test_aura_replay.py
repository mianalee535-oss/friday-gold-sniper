"""Tests for AURA's causal historical observation replay."""
import unittest
from unittest.mock import patch
import aura_replay
from datetime import datetime, timedelta, timezone

from aura_replay import replay_candles


def make_bars(n=40):
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    bars = []
    for i in range(n):
        opened = start + timedelta(minutes=15 * i)
        closed = opened + timedelta(minutes=15)
        bars.append({
            "open_time": opened.isoformat(), "close_time": closed.isoformat(),
            "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        })
    return bars


def replay(bars):
    return replay_candles(
        bars, instrument="XAUUSD", interval="M15", price_side="MID",
        data_source_id="historical-feed-2027", volume_provenance="UNAVAILABLE")


class AURAReplayTests(unittest.TestCase):
    def test_valid_history_produces_causal_observations(self):
        result = replay(make_bars())
        self.assertEqual(result.state, "VERIFIED")
        self.assertEqual(len(result.observations), 10)
        self.assertFalse(result.actionable)

    def test_all_same_ohlc_origin_cannot_fake_independence(self):
        result = replay(make_bars())
        self.assertTrue(all(x.verdict.state == "NO_TRADE" for x in result.observations))

    def test_future_append_does_not_change_prior_observations(self):
        bars = make_bars(40)
        before = replay(bars)
        extended = make_bars(42)
        extended[-1].update(open=100, high=120, low=80, close=115)
        after = replay(extended)
        self.assertEqual(before.observations, after.observations[:len(before.observations)])

    def test_invalid_ohlc_fails_closed(self):
        bars = make_bars()
        bars[-1]["low"] = 120.0
        self.assertEqual(replay(bars).state, "UNAVAILABLE")

    def test_duplicate_timestamp_fails_closed(self):
        bars = make_bars()
        bars[-1]["open_time"] = bars[-2]["open_time"]
        self.assertEqual(replay(bars).state, "UNAVAILABLE")

    def test_short_history_fails_closed(self):
        self.assertEqual(replay(make_bars(30)).state, "UNAVAILABLE")

    def test_missing_data_source_id_fails_closed(self):
        result = replay_candles(
            make_bars(), instrument="XAUUSD", interval="M15",
            price_side="MID", data_source_id="")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_replay_keeps_research_only_label(self):
        result = replay(make_bars())
        self.assertTrue(result.research_only)
        self.assertTrue(all(x.research_only for x in result.observations))
        self.assertFalse(any(x.verdict.actionable for x in result.observations))

    def test_replay_reports_missing_session_and_news_gates(self):
        result = replay(make_bars())
        self.assertTrue(any("Session and news gates were not supplied" in reason
                            for reason in result.reasons))

    def test_replay_uses_bounded_detector_windows(self):
        bars = make_bars(120)
        lengths = {"context": [], "structure": [], "momentum": [], "validation": []}
        original_context = aura_replay.analyse_timeframe
        original_structure = aura_replay.detect_price_events
        original_momentum = aura_replay.detect_momentum_expansion
        original_validation = aura_replay.validate_market_data

        def context_spy(data, timeframe):
            lengths["context"].append(len(data))
            return original_context(data, timeframe)

        def structure_spy(data, lookback=20):
            lengths["structure"].append(len(data))
            return original_structure(data, lookback)

        def momentum_spy(data):
            lengths["momentum"].append(len(data))
            return original_momentum(data)

        def validation_spy(data, **kwargs):
            lengths["validation"].append(len(data))
            return original_validation(data, **kwargs)

        with patch.object(aura_replay, "analyse_timeframe", side_effect=context_spy), \
             patch.object(aura_replay, "detect_price_events", side_effect=structure_spy), \
             patch.object(aura_replay, "detect_momentum_expansion", side_effect=momentum_spy), \
             patch.object(aura_replay, "validate_market_data", side_effect=validation_spy):
            result = replay(bars)
        self.assertEqual(result.state, "VERIFIED")
        self.assertLessEqual(max(lengths["context"]), 40)
        self.assertLessEqual(max(lengths["structure"]), 21)
        self.assertLessEqual(max(lengths["momentum"]), 31)
        self.assertEqual(lengths["validation"], [120])

    def test_context_window_matches_full_history_features(self):
        bars = make_bars(80)
        full = aura_replay.analyse_timeframe(bars, "M15")
        tail = aura_replay.analyse_timeframe(bars[-40:], "M15")
        for field in ("close", "ema_fast", "ema_slow", "atr", "trend",
                      "volatility", "structure", "compression", "range_high", "range_low"):
            self.assertEqual(getattr(full, field), getattr(tail, field), field)

    def test_configured_archive_gap_limit_rejects_large_gap(self):
        bars = make_bars(40)
        bars[35]["open_time"] = (
            datetime.fromisoformat(bars[34]["close_time"]) + timedelta(minutes=30)
        ).isoformat()
        bars[35]["close_time"] = (
            datetime.fromisoformat(bars[35]["open_time"]) + timedelta(minutes=15)
        ).isoformat()
        result = replay_candles(
            bars, instrument="XAUUSD", interval="M15", price_side="MID",
            data_source_id="historical-feed-2027", max_gap_seconds=900)
        self.assertEqual(result.state, "UNAVAILABLE")
        self.assertTrue(any("gap exceeds configured" in issue for issue in result.reasons))

    def test_archive_gap_limit_is_optional_for_session_closures(self):
        bars = make_bars(40)
        for index in range(35, len(bars)):
            bars[index]["open_time"] = (
                datetime.fromisoformat(bars[index]["open_time"]) + timedelta(hours=48)
            ).isoformat()
            bars[index]["close_time"] = (
                datetime.fromisoformat(bars[index]["close_time"]) + timedelta(hours=48)
            ).isoformat()
        result = replay_candles(
            bars, instrument="XAUUSD", interval="M15", price_side="MID",
            data_source_id="historical-feed-2027")
        self.assertEqual(result.state, "VERIFIED")

    def test_structure_lookback_validation_fails_closed(self):
        result = replay_candles(
            make_bars(), instrument="XAUUSD", interval="M15", price_side="MID",
            data_source_id="feed", structure_lookback=2)
        self.assertEqual(result.state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
