"""Tests for official BEA and Census schedule extraction."""
import unittest

from friday2_econ_schedule import (
    ScheduleUnavailable, parse_bea_schedule, parse_census_schedule,
)


class OfficialEconomicScheduleTests(unittest.TestCase):
    def test_bea_extracts_release_date_title_and_local_time_without_timezone(self):
        raw = b"""<html><th>Year 2027</th><table><tr>
          <td class="scheduled-date no-wrap"><div class="release-date">January 7</div>
          <small>8:30 AM</small></td>
          <td class="release-title views-field">U.S. International Trade</td>
          </tr></table></html>"""
        event = parse_bea_schedule(raw, "https://www.bea.gov/news/schedule/next-year")[0]
        self.assertEqual(event["date"], "2027-01-07")
        self.assertEqual(event["local_time"], "8:30 AM")
        self.assertIsNone(event["timestamp"])
        self.assertIsNone(event["timezone"])

    def test_bea_to_be_announced_release_keeps_date_unavailable(self):
        raw = (b'<th>Year 2027</th><tr><td class="scheduled-date">'
               b'<small>To Be Announced<br />November 2027</small></td>'
               b'<td class="release-title">Outdoor Recreation Economic Statistics</td></tr>')
        event = parse_bea_schedule(raw, "https://www.bea.gov/")[0]
        self.assertIsNone(event["date"])
        self.assertIsNone(event["local_time"])
        self.assertEqual(event["schedule_status"], "TENTATIVE_DATE_UNAVAILABLE")

    def test_bea_missing_year_or_empty_table_fails_closed(self):
        with self.assertRaises(ScheduleUnavailable):
            parse_bea_schedule(b"<html><table></table></html>", "https://www.bea.gov/")
        with self.assertRaises(ScheduleUnavailable):
            parse_bea_schedule(b"<html><th>Year 2027</th></html>", "https://www.bea.gov/")

    def test_census_extracts_sort_key_and_preserves_local_time(self):
        raw = (b'<table><tr><td><a>Construction Spending</a></td>'
               b'<td sorttable_customkey="202701041000">January 4, 2027</td>'
               b'<td>10:00 AM</td><td>November 2026</td></tr></table>')
        event = parse_census_schedule(raw, "https://www.census.gov/economic-indicators/calendar-listview.html")[0]
        self.assertEqual(event["date"], "2027-01-04")
        self.assertEqual(event["local_time"], "10:00")
        self.assertEqual(event["period_covered"], "November 2026")
        self.assertIsNone(event["timestamp"])
        self.assertIsNone(event["timezone"])


    def test_census_exact_release_families_receive_eastern_timezone_attestation(self):
        rows = [
            (b"U.S. International Trade in Goods and Services",
             b"202701070830", b"8:30 AM"),
            (b"Advance Economic Indicators Report (International Trade, Retail, & Wholesale)",
             b"202701270830", b"8:30 AM"),
            (b"Preliminary U.S. Imports for Consumption of Steel Products",
             b"202701271000", b"10:00 AM"),
        ]
        raw = b"<table>" + b"".join(
            b"<tr><td>" + title + b"</td><td sorttable_customkey=\"" + key +
            b"\">date</td><td>" + clock + b"</td><td>period</td></tr>"
            for title, key, clock in rows
        ) + b"</table>"
        events = parse_census_schedule(
            raw, "https://www.census.gov/economic-indicators/calendar-listview.html"
        )
        self.assertEqual(len(events), 3)
        for event in events:
            self.assertEqual(event["timezone"], "America/New_York")
            self.assertIsNotNone(event["timestamp"])
            self.assertEqual(event["time_basis"], "OFFICIAL_SOURCE_EASTERN_TIME")
            self.assertEqual(event["timezone_attestation"]["evidence_url"],
                             "https://www.census.gov/foreign-trade/schedule.html")

    def test_census_known_family_time_conflict_fails_closed(self):
        raw = (b'<tr><td>U.S. International Trade in Goods and Services</td>'
               b'<td sorttable_customkey="202701071000">January 7, 2027</td>'
               b'<td>10:00 AM</td><td>November 2026</td></tr>')
        with self.assertRaises(ScheduleUnavailable):
            parse_census_schedule(
                raw, "https://www.census.gov/economic-indicators/calendar-listview.html"
            )

    def test_census_timezone_attestation_does_not_apply_to_other_source_urls(self):
        raw = (b'<tr><td>U.S. International Trade in Goods and Services</td>'
               b'<td sorttable_customkey="202701070830">January 7, 2027</td>'
               b'<td>8:30 AM</td><td>November 2026</td></tr>')
        event = parse_census_schedule(raw, "https://www.census.gov/other-calendar.html")[0]
        self.assertIsNone(event["timezone"])
        self.assertIsNone(event["timestamp"])

    def test_census_display_time_conflict_fails_closed(self):
        raw = (b'<tr><td>Construction Spending</td>'
               b'<td sorttable_customkey="202701041000">January 4, 2027</td>'
               b'<td>8:30 AM</td><td>November 2026</td></tr>')
        with self.assertRaises(ScheduleUnavailable):
            parse_census_schedule(raw, "https://www.census.gov/")

    def test_duplicate_rows_fail_closed(self):
        row = (b'<tr><td>Construction Spending</td>'
               b'<td sorttable_customkey="202701041000">January 4, 2027</td>'
               b'<td>10:00 AM</td><td>November 2026</td></tr>')
        with self.assertRaises(ScheduleUnavailable):
            parse_census_schedule(row + row, "https://www.census.gov/")


if __name__ == "__main__":
    unittest.main()
