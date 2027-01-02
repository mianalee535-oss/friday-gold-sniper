"""Tests for AURA's provenance-tagged session schedule validator."""
import unittest
from aura_session import verify_session_schedule


def schedule(**overrides):
    weekly = {str(i): [] for i in range(7)}
    weekly["0"] = [{"name": "DAY", "open": "08:00", "close": "17:00"}]
    data = {
        "source_status": "VERIFIED", "source_id": "calendar-feed-v1", "version": "2027.1",
        "instrument": "XAUUSD", "timezone": "UTC",
        "published_at": "2027-01-01T00:00:00Z",
        "valid_from": "2027-01-01", "valid_until": "2027-12-31",
        "weekly_sessions": weekly, "holidays": [], "max_age_seconds": 604800,
    }
    data.update(overrides)
    return data


class AURASessionTests(unittest.TestCase):
    def test_active_session_is_verified_open(self):
        result = verify_session_schedule("2027-01-04T10:00:00Z", "XAUUSD", schedule())
        self.assertEqual(result.state, "VERIFIED")
        self.assertTrue(result.is_open)
        self.assertEqual(result.session, "DAY")

    def test_outside_session_is_verified_closed(self):
        result = verify_session_schedule("2027-01-04T18:00:00Z", "XAUUSD", schedule())
        self.assertEqual(result.state, "VERIFIED")
        self.assertFalse(result.is_open)

    def test_timezone_conversion_is_respected(self):
        result = verify_session_schedule(
            "2027-01-04T08:00:00Z", "XAUUSD",
            schedule(timezone="Europe/London"))
        self.assertTrue(result.is_open)

    def test_declared_holiday_is_closed(self):
        result = verify_session_schedule(
            "2027-01-04T10:00:00Z", "XAUUSD",
            schedule(holidays=["2027-01-04"]))
        self.assertEqual(result.state, "VERIFIED")
        self.assertFalse(result.is_open)

    def test_stale_schedule_fails_closed(self):
        result = verify_session_schedule(
            "2027-01-10T00:00:00Z", "XAUUSD",
            schedule(max_age_seconds=3600))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_unverified_schedule_source_fails_closed(self):
        result = verify_session_schedule(
            "2027-01-04T10:00:00Z", "XAUUSD",
            schedule(source_status="UNAVAILABLE"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_instrument_mismatch_fails_closed(self):
        result = verify_session_schedule("2027-01-04T10:00:00Z", "EURUSD", schedule())
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_naive_current_time_fails_closed(self):
        result = verify_session_schedule("2027-01-04T10:00:00", "XAUUSD", schedule())
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_invalid_timezone_fails_closed(self):
        result = verify_session_schedule(
            "2027-01-04T10:00:00Z", "XAUUSD", schedule(timezone="Not/AZone"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_incomplete_weekly_schedule_fails_closed(self):
        result = verify_session_schedule(
            "2027-01-04T10:00:00Z", "XAUUSD", schedule(weekly_sessions={"0": []}))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_overnight_session_is_detected_after_midnight(self):
        weekly = {str(i): [] for i in range(7)}
        weekly["6"] = [{"name": "OVERNIGHT", "open": "22:00", "close": "02:00"}]
        result = verify_session_schedule(
            "2027-01-04T01:00:00Z", "XAUUSD", schedule(weekly_sessions=weekly))
        self.assertTrue(result.is_open)
        self.assertEqual(result.session, "OVERNIGHT")

    def test_missing_schedule_version_fails_closed(self):
        data = schedule()
        data.pop("version")
        self.assertEqual(
            verify_session_schedule("2027-01-04T10:00:00Z", "XAUUSD", data).state,
            "UNAVAILABLE")

    def test_overlapping_sessions_return_conflict(self):
        weekly = {str(i): [] for i in range(7)}
        weekly["0"] = [
            {"name": "LONDON", "open": "08:00", "close": "17:00"},
            {"name": "OVERLAP", "open": "09:00", "close": "18:00"},
        ]
        result = verify_session_schedule(
            "2027-01-04T10:00:00Z", "XAUUSD", schedule(weekly_sessions=weekly))
        self.assertEqual(result.state, "CONFLICT")
        self.assertIsNone(result.is_open)

    def test_previous_weekday_overnight_is_not_used_before_validity_start(self):
        weekly = {str(i): [] for i in range(7)}
        weekly["6"] = [{"name": "OVERNIGHT", "open": "22:00", "close": "02:00"}]
        result = verify_session_schedule(
            "2027-01-04T01:00:00Z", "XAUUSD",
            schedule(weekly_sessions=weekly, valid_from="2027-01-04"))
        self.assertFalse(result.is_open)

    def test_extreme_timestamp_timezone_conversion_fails_closed(self):
        result = verify_session_schedule(
            "0001-01-01T00:00:00+00:00", "XAUUSD",
            schedule(timezone="Pacific/Kiritimati"))
        self.assertEqual(result.state, "UNAVAILABLE")

    def test_invalid_session_time_fails_closed(self):
        weekly = {str(i): [] for i in range(7)}
        weekly["0"] = [{"name": "BAD", "open": "25:00", "close": "02:00"}]
        result = verify_session_schedule(
            "2027-01-04T10:00:00Z", "XAUUSD", schedule(weekly_sessions=weekly))
        self.assertEqual(result.state, "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
