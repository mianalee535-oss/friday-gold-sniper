"""Tests for official FOMC schedule and Eastern-time attestation."""
import unittest
from datetime import datetime, timezone

from friday2_fomc import (
    FOMCUnavailable, FOMC_CALENDAR_URL, FOMC_REVISION_URL,
    FOMC_TIME_POLICY_URL, parse_fomc_calendar,
)


MEETINGS = [
    ("January", "26-27"),
    ("March", "16-17*"),
    ("April", "27-28"),
    ("June", "8-9*"),
    ("July", "27-28"),
    ("September", "14-15*"),
    ("October", "26-27"),
    ("November", "16-17*"),
]


def calendar_html(strategy_label=True):
    blocks = ['<!doctype html><html><body><h4>2027 FOMC Meetings</h4>']
    for month, days in MEETINGS:
        blocks.append(f"<h5>{month}</h5><p>{days}</p>")
        if month == "October" and strategy_label:
            blocks.append("<p>Monetary Policy Strategy Meeting</p>")
    blocks.append(
        "<p>Note: Each meeting date is tentative until confirmed at the meeting "
        "immediately preceding it.</p><p>Last Update: December 30, 2026</p>"
        "</body></html>"
    )
    return "".join(blocks).encode()


def revision_html():
    dates = [
        "January 26-27", "March 16-17", "April 27-28", "June 8-9",
        "July 27-28", "September 14-15", "October 26-27", "November 16-17",
    ]
    return (
        "<!doctype html><html><body><h1>Revised tentative schedule of "
        "Federal Open Market Committee meetings in 2027</h1>"
        "<p>The Committee plans to meet on the dates listed below and will announce "
        "its policy decision as usual on the second day of each meeting, except "
        "the October 26-27 meeting. " + "; ".join(dates) +
        "</p></body></html>"
    ).encode()


def time_policy_html():
    return (
        "<!doctype html><html><body><p>The Committee releases a policy statement "
        "at 2 p.m. Eastern Time on the second day of each regularly scheduled meeting, "
        "and the Chair holds a news conference at 2:30 p.m. Eastern Time the same day."
        "</p></body></html>"
    ).encode()


class OfficialFOMCTests(unittest.TestCase):
    def parse(self, calendar=None, revision=None, policy=None):
        return parse_fomc_calendar(
            calendar or calendar_html(),
            FOMC_CALENDAR_URL,
            revision if revision is not None else revision_html(),
            FOMC_REVISION_URL,
            policy if policy is not None else time_policy_html(),
            FOMC_TIME_POLICY_URL,
        )

    def test_extracts_regular_policy_events_and_strategy_only_meeting(self):
        events = self.parse()
        self.assertEqual(len(events), 15)
        statements = [e for e in events if e["title"] == "FOMC Policy Statement"]
        conferences = [e for e in events if e["title"] == "FOMC Press Conference"]
        strategy = [e for e in events if e["meeting_type"] == "STRATEGY_ONLY"]
        self.assertEqual(len(statements), 7)
        self.assertEqual(len(conferences), 7)
        self.assertEqual(len(strategy), 1)
        self.assertEqual(strategy[0]["date"], "2027-10-26")
        self.assertEqual(strategy[0]["end_date"], "2027-10-27")
        self.assertIsNone(strategy[0]["timestamp"])
        self.assertFalse(any(e["date"] == "2027-10-27" for e in statements))
        jan = next(e for e in statements if e["date"] == "2027-01-27")
        mar = next(e for e in statements if e["date"] == "2027-03-17")
        nov = next(e for e in statements if e["date"] == "2027-11-17")
        self.assertEqual(jan["local_time"], "14:00")
        self.assertEqual(datetime.fromtimestamp(jan["timestamp"], timezone.utc).strftime("%H:%M"), "19:00")
        self.assertEqual(datetime.fromtimestamp(mar["timestamp"], timezone.utc).strftime("%H:%M"), "18:00")
        self.assertEqual(datetime.fromtimestamp(nov["timestamp"], timezone.utc).strftime("%H:%M"), "19:00")
        self.assertTrue(all(e["schedule_status"] == "TENTATIVE" for e in events))
        self.assertTrue(all(e["timezone"] == "America/New_York" for e in statements + conferences))

    def test_missing_october_strategy_label_fails_closed(self):
        with self.assertRaises(FOMCUnavailable):
            self.parse(calendar=calendar_html(strategy_label=False))

    def test_missing_press_conference_time_policy_fails_closed(self):
        bad_policy = time_policy_html().replace(b"2:30 p.m. Eastern Time", b"3:00 p.m. Eastern Time")
        with self.assertRaises(FOMCUnavailable):
            self.parse(policy=bad_policy)

    def test_calendar_and_revised_schedule_date_conflict_fails_closed(self):
        bad_revision = revision_html().replace(b"March 16-17", b"March 17-18")
        with self.assertRaises(FOMCUnavailable):
            self.parse(revision=bad_revision)

    def test_non_allowlisted_source_url_fails_closed(self):
        with self.assertRaises(FOMCUnavailable):
            parse_fomc_calendar(
                calendar_html(), "https://example.com/fomc",
                revision_html(), FOMC_REVISION_URL,
                time_policy_html(), FOMC_TIME_POLICY_URL,
            )


if __name__ == "__main__":
    unittest.main()
