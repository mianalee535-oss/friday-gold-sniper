"""Tests for raw official news-source archival and fail-closed behavior."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from friday2_official_news_archive import (
    SOURCES, archive_sources, fetch_source,
)


class FakeResponse:
    def __init__(self, body, content_type, final_url=None, status=200):
        self.body = body
        self.status = status
        self.headers = {"Content-Type": content_type, "Last-Modified": "Wed, 30 Dec 2026 12:00:00 GMT"}
        self.final_url = final_url
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def geturl(self):
        return self.final_url or "https://www.bls.gov/schedule/2027/"
    def read(self, size=-1):
        return self.body[:size]


class OfficialNewsArchiveTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)

    def test_sources_are_https_and_host_allowlisted(self):
        for spec in SOURCES.values():
            self.assertTrue(spec["url"].startswith("https://"))
            self.assertEqual(spec["host"], __import__("urllib.parse").parse.urlparse(spec["url"]).hostname)

    def test_fetch_rejects_off_host_redirect(self):
        spec = SOURCES["bls_schedule_2027"]
        response = FakeResponse(b"<!doctype html><html></html>", "text/html",
                                "https://example.com/mirror")
        row, body = fetch_source("bls", spec, opener=lambda *a, **k: response,
                                 fetched_at=self.now)
        self.assertIsNone(body)
        self.assertEqual(row["status"], "UNAVAILABLE")
        self.assertIn("redirected", row["reason"])

    def test_fetch_validates_pdf_signature(self):
        spec = SOURCES["omb_pfei_2027"]
        response = FakeResponse(b"not a pdf", "application/pdf",
                                "https://www.whitehouse.gov/doc.pdf")
        row, body = fetch_source("omb", spec, opener=lambda *a, **k: response,
                                 fetched_at=self.now)
        self.assertIsNone(body)
        self.assertIn("signature", row["reason"])

    def test_archive_records_hashes_and_scope_without_clearance(self):
        def opener(request, timeout):
            host = __import__("urllib.parse").parse.urlparse(request.full_url).hostname
            if request.full_url.endswith(".ics"):
                body = (b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:bls-1\r\n"
                        b"SUMMARY:Employment Situation\r\nDTSTART:20270108T133000Z\r\n"
                        b"END:VEVENT\r\nEND:VCALENDAR\r\n")
                return FakeResponse(body, "text/calendar", request.full_url)
            if host == "www.bea.gov":
                body = (b'<html><th>Year 2027</th><tr><td class="scheduled-date">'
                        b'<div class="release-date">January 7</div><small>8:30 AM</small></td>'
                        b'<td class="release-title">U.S. International Trade</td></tr></html>')
                return FakeResponse(body, "text/html", request.full_url)
            if host == "www.census.gov":
                body = (b'<html><table><tr><td><a>Construction Spending</a></td>'
                        b'<td sorttable_customkey="202701041000">January 4, 2027</td>'
                        b'<td>10:00 AM</td><td>November 2026</td></tr></table></html>')
                return FakeResponse(body, "text/html", request.full_url)
            kind = "pdf" if host == "www.whitehouse.gov" else "html"
            body = b"%PDF-1.7 fake" if kind == "pdf" else b"<!doctype html><html><title>Schedule</title></html>"
            ctype = "application/pdf" if kind == "pdf" else "text/html"
            return FakeResponse(body, ctype, request.full_url)
        omb_fixture = [{
            "source_id": "omb_pfei_2027", "source_url": SOURCES["omb_pfei_2027"]["url"],
            "title": "Employment Situation", "date": "2027-01-08",
            "local_time": None, "timezone": None, "timestamp": None,
            "time_basis": "SOURCE_LOCAL_TIMEZONE_UNSPECIFIED",
        }]
        fomc_fixture = [{
            "source_id": "fed_fomc_calendar_2027",
            "source_url": SOURCES["fed_fomc_calendar_2027"]["url"],
            "title": "FOMC Policy Statement", "date": "2027-01-27",
            "local_time": "14:00", "timezone": "America/New_York",
            "timestamp": 1801076400,
            "time_basis": "OFFICIAL_SOURCE_EASTERN_TIME",
            "timezone_attestation": {"evidence_url": SOURCES["fed_fomc_release_time_policy"]["url"]},
        }]
        with tempfile.TemporaryDirectory() as tmp, patch(
            "friday2_omb_pfei.parse_omb_pfei_pdf", return_value=omb_fixture
        ), patch("friday2_fomc.parse_fomc_calendar", return_value=fomc_fixture):
            manifest = archive_sources(tmp, opener=opener, fetched_at=self.now)
            self.assertEqual(manifest["status"], "COMPLETE_SNAPSHOT")
            self.assertEqual(manifest["archived_count"], len(SOURCES))
            self.assertEqual(manifest["trading_clearance"], "NEVER_GRANTED_BY_THIS_ARCHIVE")
            self.assertEqual(manifest["event_extraction"]["status"], "EXTRACTED_LIMITED_FIELDS")
            self.assertEqual(manifest["event_extraction"]["event_count"], 1)
            self.assertEqual(manifest["additional_event_extractions"]["bea_schedule_2027"]["status"],
                             "EXTRACTED_LIMITED_FIELDS")
            self.assertEqual(manifest["additional_event_extractions"]["census_schedule_2027"]["status"],
                             "EXTRACTED_LIMITED_FIELDS")
            self.assertEqual(manifest["additional_event_extractions"]["census_schedule_2027"]["timezone_attested_event_count"], 0)
            self.assertEqual(manifest["additional_event_extractions"]["census_schedule_2027"]["timezone_unattested_event_count"], 1)
            self.assertEqual(manifest["additional_event_extractions"]["omb_pfei_2027"]["status"],
                             "EXTRACTED_LIMITED_FIELDS")
            self.assertEqual(manifest["additional_event_extractions"]["fed_fomc_calendar_2027"]["status"],
                             "EXTRACTED_LIMITED_FIELDS")
            self.assertEqual(manifest["additional_event_extractions"]["fed_fomc_calendar_2027"]["timezone_attested_event_count"], 1)
            self.assertEqual(manifest["additional_event_extractions"]["fed_fomc_calendar_2027"]["timezone_unattested_event_count"], 0)
            self.assertEqual(manifest["event_reconciliation"]["status"],
                             "RECONCILED_AVAILABLE_SOURCES")
            self.assertEqual(manifest["event_reconciliation"]["source_count"], 5)
            self.assertEqual(manifest["event_reconciliation"]["event_count"], 5)
            root = Path(tmp) / "20261231T120000Z"
            saved = json.loads((root / "manifest.json").read_text())
            self.assertEqual(len(saved["sources"]), len(SOURCES))
            events = json.loads((root / "bls_events.json").read_text())
            omb_events = json.loads((root / "omb_events.json").read_text())
            fomc_events = json.loads((root / "fomc_events.json").read_text())
            self.assertEqual(omb_events["events"][0]["source_id"], "omb_pfei_2027")
            self.assertEqual(fomc_events["events"][0]["source_id"], "fed_fomc_calendar_2027")
            self.assertEqual(events["events"][0]["title"], "Employment Situation")
            self.assertEqual(events["source_sha256"], next(
                row["sha256"] for row in saved["sources"]
                if row["source_id"] == "bls_official_ical"))
            self.assertTrue(all(len(row["sha256"]) == 64 for row in saved["sources"]))

    def test_any_missing_source_makes_archive_partial_and_cli_failure_status(self):
        def opener(request, timeout):
            if "bea.gov" in request.full_url:
                raise OSError("source offline")
            host = __import__("urllib.parse").parse.urlparse(request.full_url).hostname
            if request.full_url.endswith(".ics"):
                body = (b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:bls-1\r\n"
                        b"SUMMARY:Employment Situation\r\nDTSTART:20270108T133000Z\r\n"
                        b"END:VEVENT\r\nEND:VCALENDAR\r\n")
                return FakeResponse(body, "text/calendar", request.full_url)
            body = b"%PDF-1.7 fake" if host == "www.whitehouse.gov" else b"<!doctype html><html></html>"
            ctype = "application/pdf" if host == "www.whitehouse.gov" else "text/html"
            return FakeResponse(body, ctype, request.full_url)
        with tempfile.TemporaryDirectory() as tmp:
            manifest = archive_sources(tmp, opener=opener, fetched_at=self.now)
            self.assertEqual(manifest["status"], "PARTIAL_UNAVAILABLE")
            self.assertEqual(manifest["archived_count"], len(SOURCES) - 1)
            self.assertEqual(manifest["trading_clearance"], "NEVER_GRANTED_BY_THIS_ARCHIVE")
            self.assertEqual(next(row for row in manifest["sources"] if row["source_id"] == "bea_schedule_2027")["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
