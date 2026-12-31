"""Tests for strict OMB PFEI PDF schedule extraction."""
import sys
import types
import unittest
from unittest.mock import patch

from friday2_omb_pfei import OMBUnavailable, parse_omb_pfei_pdf


MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


class FakePage:
    def __init__(self, tables):
        self.tables = tables

    def extract_text(self):
        return "SCHEDULE OF RELEASE DATES FOR PRINCIPAL FEDERAL ECONOMIC INDICATORS FOR 2027"

    def extract_tables(self):
        return self.tables


class FakePdf:
    def __init__(self, pages):
        self.pages = pages

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _table(title, footnote="", cell_value="20"):
    header = ["DEPT", "AGENCY/INDICATORS", *MONTHS]
    row = ["COMMERCE", title + footnote, *([cell_value] + ["20"] * 11)]
    second = ["COMMERCE", "Secondary " + title, *(["21"] * 12)]
    return [header, row, second]


def _pdf_module(pages):
    return types.SimpleNamespace(open=lambda _stream: FakePdf(pages))


class OfficialOMBPDFTests(unittest.TestCase):
    def test_extracts_dates_and_release_time_footnotes(self):
        tables = [
            _table("Noon indicator", "¹"),
            _table("Afternoon indicator", "²"),
            _table("Weekly indicator", "⁶", "7\n14\n21\n28"),
            _table("Indicator four"),
            _table("Indicator five"),
            _table("Indicator six"),
        ]
        pages = [FakePage([tables[0]]), FakePage([tables[1]]),
                 FakePage([tables[2], tables[3]]),
                 FakePage([tables[4], tables[5]])]
        with patch.dict(sys.modules, {"pdfplumber": _pdf_module(pages)}):
            events = parse_omb_pfei_pdf(b"%PDF-test")
        noon = next(e for e in events if e["title"] == "Noon indicator")
        afternoon = next(e for e in events if e["title"] == "Afternoon indicator")
        weekly = [e for e in events if e["title"] == "Weekly indicator"]
        self.assertEqual(noon["local_time"], "12:00")
        self.assertEqual(afternoon["local_time"], "15:00")
        self.assertIsNone(noon["timezone"])
        self.assertIsNone(noon["timestamp"])
        self.assertEqual(len(weekly), 15)
        self.assertTrue(all(e["footnote_ids"] == [6] for e in weekly))
        self.assertEqual(weekly[0]["date"], "2027-01-07")
        self.assertEqual(weekly[3]["date"], "2027-01-28")
        self.assertEqual(weekly[0]["pdf_page"], 3)

    def test_same_title_on_separate_pdf_tables_keeps_provenance(self):
        pages = [FakePage([_table("Joint release")]),
                 FakePage([_table("Joint release")]),
                 FakePage([_table("Third"), _table("Fourth")]),
                 FakePage([_table("Fifth"), _table("Sixth")])]
        with patch.dict(sys.modules, {"pdfplumber": _pdf_module(pages)}):
            events = parse_omb_pfei_pdf(b"%PDF-test")
        joint = [e for e in events if e["title"] == "Joint release"]
        self.assertEqual(len(joint), 24)
        self.assertEqual({e["pdf_page"] for e in joint}, {1, 2})

    def test_missing_tables_fails_closed(self):
        pages = [FakePage([]) for _ in range(4)]
        with patch.dict(sys.modules, {"pdfplumber": _pdf_module(pages)}):
            with self.assertRaises(OMBUnavailable):
                parse_omb_pfei_pdf(b"%PDF-test")

    def test_short_document_fails_closed(self):
        pages = [FakePage([_table("Only one")])]
        with patch.dict(sys.modules, {"pdfplumber": _pdf_module(pages)}):
            with self.assertRaises(OMBUnavailable):
                parse_omb_pfei_pdf(b"%PDF-test")

    def test_invalid_pdf_signature_fails_closed(self):
        with self.assertRaises(OMBUnavailable):
            parse_omb_pfei_pdf(b"not a pdf")


if __name__ == "__main__":
    unittest.main()
