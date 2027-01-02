"""Tests for AURA's provenance-tagged volume-profile auction observer."""
import unittest
from aura_auction import observe_auction_value


def profile(**overrides):
    data = {
        "source_status": "VERIFIED", "source_id": "profile-provider-x",
        "version": "profile-v1", "instrument": "XAUUSD", "price_side": "MID",
        "volume_provenance": "BROKER",
        "period_start": "2027-01-04T00:00:00Z",
        "period_end": "2027-01-04T09:00:00Z",
        "published_at": "2027-01-04T09:01:00Z", "max_age_seconds": 86400,
        "value_area_low": 99.0, "value_area_high": 101.0,
        "point_of_control": 100.0, "total_volume": 1000.0,
    }
    data.update(overrides)
    return data


def bars(previous=100.0, close=102.0, high=102.5, low=99.5):
    return (
        {"close_time": "2027-01-04T09:45:00Z", "close": previous},
        {"close_time": "2027-01-04T10:00:00Z",
         "open": 100.0, "high": high, "low": low, "close": close},
    )


def observe(previous=100.0, close=102.0, high=102.5, low=99.5, **profile_args):
    old, latest = bars(previous, close, high, low)
    return observe_auction_value(
        as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side="MID",
        previous_bar=old, latest_bar=latest, profile=profile(**profile_args))


class AURAAuctionTests(unittest.TestCase):
    def test_first_close_above_value_is_testing_above(self):
        result = observe(previous=100, close=102)
        self.assertEqual(result.classification, "TESTING_ABOVE_VALUE")
        self.assertEqual(result.direction, "BULLISH")

    def test_two_closes_above_value_are_accepted_above(self):
        result = observe(previous=102, close=103, high=104, low=99.5)
        self.assertEqual(result.state, "VERIFIED", result.reason)
        self.assertEqual(result.classification, "ACCEPTED_ABOVE_VALUE")

    def test_first_close_below_value_is_testing_below(self):
        result = observe(previous=100, close=98, high=100.5, low=97)
        self.assertEqual(result.state, "VERIFIED", result.reason)
        self.assertEqual(result.classification, "TESTING_BELOW_VALUE")
        self.assertEqual(result.direction, "BEARISH")

    def test_two_closes_below_value_are_accepted_below(self):
        result = observe(previous=98, close=97, high=100.5, low=96.5)
        self.assertEqual(result.state, "VERIFIED", result.reason)
        self.assertEqual(result.classification, "ACCEPTED_BELOW_VALUE")

    def test_upper_wick_rejection_is_bearish(self):
        result = observe(previous=100, close=100.5, high=102, low=100)
        self.assertEqual(result.classification, "REJECTED_ABOVE_VALUE")
        self.assertEqual(result.direction, "BEARISH")

    def test_lower_wick_rejection_is_bullish(self):
        result = observe(previous=100, close=99.5, high=100, low=98)
        self.assertEqual(result.classification, "REJECTED_BELOW_VALUE")
        self.assertEqual(result.direction, "BULLISH")

    def test_inside_value_is_neutral(self):
        result = observe(previous=100, close=100.5, high=100.8, low=99.5)
        self.assertEqual(result.classification, "INSIDE_VALUE")
        self.assertEqual(result.direction, "NEUTRAL")

    def test_stale_profile_fails_closed(self):
        result = observe(published_at="2027-01-01T00:00:00Z")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unverified_volume_source_fails_closed(self):
        result = observe(volume_provenance="UNAVAILABLE")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_price_side_mismatch_fails_closed(self):
        result = observe(price_side="BID")
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_invalid_value_area_fails_closed(self):
        result = observe(value_area_low=102, value_area_high=101)
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_point_of_control_outside_value_fails_closed(self):
        result = observe(point_of_control=103)
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unhashable_price_side_fails_closed(self):
        old, latest = bars()
        result = observe_auction_value(
            as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side=[],
            previous_bar=old, latest_bar=latest, profile=profile())
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unhashable_volume_provenance_fails_closed(self):
        result = observe(volume_provenance=[])
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_naive_as_of_fails_closed(self):
        old, latest = bars()
        result = observe_auction_value(
            as_of="2027-01-04T10:00:00", instrument="XAUUSD", price_side="MID",
            previous_bar=old, latest_bar=latest, profile=profile())
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_extremely_large_profile_number_fails_closed(self):
        result = observe(value_area_low=10**10000)
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_extremely_large_candle_number_fails_closed(self):
        result = observe(close=10**10000)
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_timestamp_offset_overflow_fails_closed(self):
        old, latest = bars()
        old["close_time"] = "0001-01-01T00:00:00+14:00"
        result = observe_auction_value(
            as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side="MID",
            previous_bar=old, latest_bar=latest, profile=profile())
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_future_candle_fails_closed(self):
        old, latest = bars()
        latest["close_time"] = "2027-01-04T10:01:00Z"
        result = observe_auction_value(
            as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side="MID",
            previous_bar=old, latest_bar=latest, profile=profile())
        self.assertEqual(result.state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
