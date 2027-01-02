"""Tests for strict BLS iCalendar extraction."""
import unittest

from friday2_bls_ical import CalendarUnavailable, parse_bls_ical


def calendar(events, timezone_component=""):
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + timezone_component + events +
            "END:VCALENDAR\r\n").encode()


def bls_timezone(daylight_rule="FREQ=YEARLY;BYMONTH=3;BYDAY=2SU"):
    return (
        "BEGIN:VTIMEZONE\r\nTZID:US-Eastern\r\n"
        "BEGIN:DAYLIGHT\r\nDTSTART:20070311T020000\r\n"
        "RRULE:" + daylight_rule + "\r\n"
        "TZOFFSETFROM:-0500\r\nTZOFFSETTO:-0400\r\nEND:DAYLIGHT\r\n"
        "BEGIN:STANDARD\r\nDTSTART:20071104T020000\r\n"
        "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU\r\n"
        "TZOFFSETFROM:-0400\r\nTZOFFSETTO:-0500\r\nEND:STANDARD\r\n"
        "END:VTIMEZONE\r\n"
    )


class BLSICalTests(unittest.TestCase):
    def test_extracts_utc_event_and_unfolds_summary(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nUID:abc\r\nDTSTART:20270108T133000Z\r\n"
            "SUMMARY:Employment Situation for\r\n December 2026\r\nEND:VEVENT\r\n"
        )
        event = parse_bls_ical(raw)[0]
        self.assertEqual(event["title"], "Employment Situation forDecember 2026")
        self.assertEqual(event["timestamp"], 1799415000)
        self.assertEqual(event["timezone"], "UTC")

    def test_extracts_explicit_timezone_event(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nUID:abc\r\nDTSTART;TZID=America/New_York:20270108T083000\r\n"
            "SUMMARY:Employment Situation\r\nEND:VEVENT\r\n"
        )
        event = parse_bls_ical(raw)[0]
        self.assertEqual(event["timezone"], "America/New_York")
        self.assertIsNotNone(event["timestamp"])

    def test_extracts_bls_published_us_eastern_alias(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nUID:bls\r\nDTSTART;TZID=US-Eastern:20270108T083000\r\n"
            "SUMMARY:Employment Situation\r\nEND:VEVENT\r\n",
            bls_timezone(),
        )
        event = parse_bls_ical(raw)[0]
        self.assertEqual(event["timezone"], "US-Eastern")
        self.assertEqual(event["timestamp"], 1799415000)


    def test_bls_alias_without_timezone_definition_fails_closed(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nUID:bls\r\nDTSTART;TZID=US-Eastern:20270108T083000\r\n"
            "SUMMARY:Employment Situation\r\nEND:VEVENT\r\n"
        )
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(raw)

    def test_changed_vtimezone_recurrence_rule_fails_closed(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nUID:bls\r\nDTSTART;TZID=US-Eastern:20270108T083000\r\n"
            "SUMMARY:Employment Situation\r\nEND:VEVENT\r\n",
            bls_timezone("FREQ=YEARLY;BYMONTH=4;BYDAY=2SU"),
        )
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(raw)

    def test_event_rrule_is_not_silently_ignored(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nUID:recurring\r\nDTSTART;TZID=America/New_York:20270108T083000\r\n"
            "RRULE:FREQ=MONTHLY;BYDAY=2FR\r\nSUMMARY:Recurring release\r\nEND:VEVENT\r\n"
        )
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(raw)

    def test_date_only_holiday_is_not_given_fake_time(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nUID:holiday\r\nDTSTART;VALUE=DATE:20270101\r\n"
            "SUMMARY:New Year's Day\r\nEND:VEVENT\r\n"
        )
        event = parse_bls_ical(raw)[0]
        self.assertTrue(event["date_only"])
        self.assertIsNone(event["timestamp"])

    def test_floating_time_fails_closed(self):
        raw = calendar(
            "BEGIN:VEVENT\r\nDTSTART:20270108T083000\r\nSUMMARY:Release\r\nEND:VEVENT\r\n"
        )
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(raw)

    def test_missing_calendar_or_empty_events_fails_closed(self):
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(b"not a calendar")
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(calendar(""))

    def test_duplicate_uid_fails_closed(self):
        event = ("BEGIN:VEVENT\r\nUID:same\r\nDTSTART:20270108T133000Z\r\n"
                 "SUMMARY:Release\r\nEND:VEVENT\r\n")
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(calendar(event + event))

    def test_unterminated_event_fails_closed(self):
        raw = calendar("BEGIN:VEVENT\r\nDTSTART:20270108T133000Z\r\nSUMMARY:Release\r\n")
        with self.assertRaises(CalendarUnavailable):
            parse_bls_ical(raw)


if __name__ == "__main__":
    unittest.main()
