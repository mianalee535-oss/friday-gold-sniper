"""Tests for AURA's momentum-to-reasoning adapter."""
import unittest
from types import SimpleNamespace

from aura_adapters import auction_finding, momentum_finding
from aura_auction import observe_auction_value
from aura_momentum import detect_momentum_expansion
from aura_reasoning import Finding, reason_over_market


def quiet_bars():
    return [{
        "open": 100.0, "high": 100.5, "low": 99.5, "close": 100.0,
        "close_time": f"2027-01-01T00:{i:02d}:00+00:00",
    } for i in range(31)]


class AURAAdapterTests(unittest.TestCase):
    def test_directional_momentum_is_verified_finding(self):
        bars = quiet_bars()
        bars[-1].update(open=100.0, high=104.0, low=99.8, close=103.8)
        finding = momentum_finding(detect_momentum_expansion(bars), source_id="m15-001")
        self.assertEqual(finding.family, "momentum_expansion")
        self.assertEqual(finding.direction, "BULLISH")
        self.assertEqual(finding.status, "VERIFIED")

    def test_no_event_remains_observed_neutral(self):
        finding = momentum_finding(detect_momentum_expansion(quiet_bars()),
                                   source_id="m15-002")
        self.assertEqual(finding.direction, "NEUTRAL")
        self.assertEqual(finding.status, "OBSERVED")

    def test_unavailable_detector_fails_closed(self):
        report = SimpleNamespace(state="UNAVAILABLE", event=None)
        finding = momentum_finding(report, source_id="m15-003")
        self.assertEqual(finding.status, "UNAVAILABLE")

    def test_verified_auction_event_maps_to_independent_finding(self):
        profile = {
            "source_status": "VERIFIED", "source_id": "profile-feed",
            "version": "v1", "instrument": "XAUUSD", "price_side": "MID",
            "volume_provenance": "BROKER",
            "period_start": "2027-01-04T00:00:00Z",
            "period_end": "2027-01-04T09:00:00Z",
            "published_at": "2027-01-04T09:01:00Z",
            "value_area_low": 99.0, "value_area_high": 101.0,
            "point_of_control": 100.0, "total_volume": 1000.0,
        }
        old = {"close_time": "2027-01-04T09:45:00Z", "close": 100.0}
        latest = {"close_time": "2027-01-04T10:00:00Z",
                  "open": 100.0, "high": 102.0, "low": 99.5, "close": 102.0}
        report = observe_auction_value(
            as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side="MID",
            previous_bar=old, latest_bar=latest, profile=profile)
        finding = auction_finding(report)
        self.assertEqual(finding.family, "auction_profile")
        self.assertEqual(finding.direction, "BULLISH")
        self.assertEqual(finding.source_id, "profile-feed")

    def test_neutral_auction_observation_stays_observed(self):
        profile = {
            "source_status": "VERIFIED", "source_id": "profile-feed",
            "version": "v1", "instrument": "XAUUSD", "price_side": "MID",
            "volume_provenance": "BROKER",
            "period_start": "2027-01-04T00:00:00Z",
            "period_end": "2027-01-04T09:00:00Z",
            "published_at": "2027-01-04T09:01:00Z",
            "value_area_low": 99.0, "value_area_high": 101.0,
            "point_of_control": 100.0, "total_volume": 1000.0,
        }
        old = {"close_time": "2027-01-04T09:45:00Z", "close": 100.0}
        latest = {"close_time": "2027-01-04T10:00:00Z",
                  "open": 100.0, "high": 100.8, "low": 99.2, "close": 100.5}
        report = observe_auction_value(
            as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side="MID",
            previous_bar=old, latest_bar=latest, profile=profile)
        self.assertEqual(auction_finding(report).status, "OBSERVED")

    def test_malformed_momentum_event_is_unavailable(self):
        report = SimpleNamespace(
            state="VERIFIED",
            event=SimpleNamespace(direction=["BULLISH"], net_move=1.0,
                                  net_move_atr=1.0, expansion_ratio=2.0))
        finding = momentum_finding(report, source_id="m15-005")
        self.assertEqual(finding.status, "UNAVAILABLE")

    def test_malformed_auction_direction_is_unavailable(self):
        report = SimpleNamespace(
            state="VERIFIED", source_id="profile-feed", direction=["BULLISH"],
            classification="TESTING_ABOVE_VALUE", reason="profile observation")
        self.assertEqual(auction_finding(report).status, "UNAVAILABLE")

    def test_separate_profile_origin_can_confirm_ohlc_structure(self):
        profile = {
            "source_status": "VERIFIED", "source_id": "independent-profile-feed",
            "version": "v1", "instrument": "XAUUSD", "price_side": "MID",
            "volume_provenance": "BROKER",
            "period_start": "2027-01-04T00:00:00Z",
            "period_end": "2027-01-04T09:00:00Z",
            "published_at": "2027-01-04T09:01:00Z",
            "value_area_low": 99.0, "value_area_high": 101.0,
            "point_of_control": 100.0, "total_volume": 1000.0,
        }
        old = {"close_time": "2027-01-04T09:45:00Z", "close": 100.0}
        latest = {"close_time": "2027-01-04T10:00:00Z",
                  "open": 100.0, "high": 102.0, "low": 99.5, "close": 102.0}
        auction = auction_finding(observe_auction_value(
            as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side="MID",
            previous_bar=old, latest_bar=latest, profile=profile))
        structure = Finding("structure", "BULLISH", "VERIFIED", ("OHLC structure observation",), "ohlc-feed")
        verdict = reason_over_market([structure, auction], {})
        self.assertEqual(verdict.state, "RESEARCH_CANDIDATE")
        self.assertFalse(verdict.actionable)

    def test_shared_profile_and_ohlc_origin_cannot_confirm_independently(self):
        profile = {
            "source_status": "VERIFIED", "source_id": "same-feed",
            "version": "v1", "instrument": "XAUUSD", "price_side": "MID",
            "volume_provenance": "BROKER",
            "period_start": "2027-01-04T00:00:00Z",
            "period_end": "2027-01-04T09:00:00Z",
            "published_at": "2027-01-04T09:01:00Z",
            "value_area_low": 99.0, "value_area_high": 101.0,
            "point_of_control": 100.0, "total_volume": 1000.0,
        }
        old = {"close_time": "2027-01-04T09:45:00Z", "close": 100.0}
        latest = {"close_time": "2027-01-04T10:00:00Z",
                  "open": 100.0, "high": 102.0, "low": 99.5, "close": 102.0}
        auction = auction_finding(observe_auction_value(
            as_of="2027-01-04T10:00:00Z", instrument="XAUUSD", price_side="MID",
            previous_bar=old, latest_bar=latest, profile=profile))
        structure = Finding("structure", "BULLISH", "VERIFIED", ("OHLC structure observation",), "same-feed")
        verdict = reason_over_market([structure, auction], {})
        self.assertEqual(verdict.state, "NO_TRADE")

    def test_missing_source_identifier_rejected(self):
        with self.assertRaises(ValueError):
            momentum_finding(SimpleNamespace(state="VERIFIED", event=None), source_id=" ")

    def test_single_momentum_family_cannot_create_candidate(self):
        bars = quiet_bars()
        bars[-1].update(open=100.0, high=104.0, low=99.8, close=103.8)
        finding = momentum_finding(detect_momentum_expansion(bars), source_id="m15-004")
        verdict = reason_over_market([finding], {})
        self.assertEqual(verdict.state, "NO_TRADE")
        self.assertFalse(verdict.actionable)


if __name__ == "__main__":
    unittest.main()
