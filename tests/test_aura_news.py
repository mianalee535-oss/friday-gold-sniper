"""Tests for AURA's provenance-tagged news blackout validator."""
import unittest
from aura_news import verify_news_risk


def feed(events=None, **overrides):
    data = {
        "source_status": "VERIFIED", "source_id": "news-feed-v1", "version": "2027.1",
        "instrument_scope": ["XAUUSD"],
        "published_at": "2027-01-04T09:59:00Z", "max_age_seconds": 900,
        "events": events or [],
    }
    data.update(overrides)
    return data


def event(**overrides):
    data = {
        "event_id": "us-cpi-2027-01", "title": "US CPI",
        "impact": "HIGH", "scheduled_at": "2027-01-04T10:00:00Z",
        "affected_instruments": ["XAUUSD"],
        "blackout_before_seconds": 300, "blackout_after_seconds": 600,
    }
    data.update(overrides)
    return data


class AURANewsTests(unittest.TestCase):
    def test_high_impact_event_inside_window_blocks(self):
        result = verify_news_risk("2027-01-04T10:02:00Z", "XAUUSD", feed([event()]))
        self.assertEqual(result.state, "VERIFIED")
        self.assertTrue(result.blocked)
        self.assertEqual(result.active_event_ids, ("us-cpi-2027-01",))

    def test_event_outside_window_does_not_block(self):
        result = verify_news_risk("2027-01-04T10:11:00Z", "XAUUSD", feed([event()]))
        self.assertFalse(result.blocked)

    def test_low_impact_event_does_not_block_high_threshold(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD", feed([event(impact="LOW")]))
        self.assertFalse(result.blocked)

    def test_stale_feed_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T12:00:00Z", "XAUUSD",
            feed(published_at="2027-01-04T09:59:00Z"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unverified_source_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD",
            feed(source_status="UNAVAILABLE"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_instrument_not_covered_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "EURUSD", feed())
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_duplicate_event_id_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD", feed([event(), event()]))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_malformed_event_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD", feed([{"event_id": "bad"}]))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_naive_event_time_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD",
            feed([event(scheduled_at="2027-01-04T10:00:00")]))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_naive_current_time_fails_closed(self):
        result = verify_news_risk("2027-01-04T10:02:00", "XAUUSD", feed())
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_empty_fresh_feed_is_clear(self):
        result = verify_news_risk("2027-01-04T10:02:00Z", "XAUUSD", feed())
        self.assertEqual(result.state, "VERIFIED")
        self.assertFalse(result.blocked)

    def test_invalid_impact_threshold_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD", feed(), minimum_impact="EXTREME")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unhashable_impact_threshold_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD", feed(), minimum_impact=[])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_extreme_blackout_window_fails_closed(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD",
            feed([event(blackout_before_seconds=10**100)]))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_wildcard_instrument_event_applies(self):
        result = verify_news_risk(
            "2027-01-04T10:02:00Z", "XAUUSD",
            feed([event(affected_instruments=["*"])]))
        self.assertTrue(result.blocked)


if __name__ == "__main__":
    unittest.main()
