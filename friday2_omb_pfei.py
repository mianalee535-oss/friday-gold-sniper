"""Strict extractor for the official OMB 2027 PFEI PDF schedule.

Only dates and release times explicitly encoded by the PDF are emitted.
The parser preserves source-local time semantics and never grants trading clearance.
"""
from __future__ import annotations

import io
import re
from datetime import date

OMB_PFEI_2027_URL = (
    "https://www.whitehouse.gov/wp-content/uploads/2026/10/FY2027-PFEI.pdf"
)
MAX_PDF_BYTES = 8_000_000
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
SUPERSCRIPTS = str.maketrans("¹²³⁴⁵⁶", "123456")


class OMBUnavailable(ValueError):
    """The OMB PDF cannot be safely interpreted."""


def _clean(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _footnote_ids(value: str) -> list[int]:
    return sorted({int(char.translate(SUPERSCRIPTS))
                   for char in value if char in "¹²³⁴⁵⁶"})


def _cell_days(value: str | None) -> tuple[list[tuple[int, str | None]], str | None]:
    """Return explicit day numbers and any accompanying reference-period text."""
    if not value or not value.strip():
        return [], None
    days = []
    metadata = []
    for line in value.splitlines():
        line = _clean(line)
        if not line or line in {"-", "--", "—"}:
            continue
        match = re.match(r"^(\d{1,2})(?:\s+(.*))?$", line)
        if match:
            days.append((int(match.group(1)), _clean(match.group(2)) or None))
        elif re.fullmatch(r"\d{1,2}", line):
            days.append((int(line), None))
        else:
            metadata.append(line)
    return days, ("; ".join(metadata) if metadata else None)


def parse_omb_pfei_pdf(raw: bytes, source_url: str = OMB_PFEI_2027_URL) -> list[dict]:
    """Extract OMB 2027 indicator dates from its ruled monthly tables.

    Fail-closed checks require the expected year, at least four pages, six
    month-header tables, and a minimum event count. Ambiguous rows are rejected.
    """
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_PDF_BYTES:
        raise OMBUnavailable("OMB PDF missing or exceeds size limit")
    if not raw.startswith(b"%PDF-"):
        raise OMBUnavailable("OMB PDF signature validation failed")
    try:
        import pdfplumber
        pdf = pdfplumber.open(io.BytesIO(raw))
    except Exception as exc:
        raise OMBUnavailable("Unable to open OMB PDF") from exc

    events: list[dict] = []
    header_count = 0
    try:
        with pdf:
            if len(pdf.pages) < 4:
                raise OMBUnavailable("OMB PDF page count below expected minimum")
            document_text = "\n".join(page.extract_text() or "" for page in pdf.pages)
            if not re.search(r"PRINCIPAL FEDERAL ECONOMIC INDICATORS\s+FOR\s+2027",
                             document_text, flags=re.I):
                raise OMBUnavailable("OMB PDF title/year not verified")
            for page_index, page in enumerate(pdf.pages, start=1):
                for table_index, table in enumerate(page.extract_tables() or [], start=1):
                    if not table:
                        continue
                    header_index = None
                    month_start = None
                    for index, row in enumerate(table):
                        normalized = [_clean(cell).upper() for cell in row]
                        for start in range(max(0, len(normalized) - 11)):
                            if tuple(normalized[start:start + 12]) == MONTHS:
                                header_index, month_start = index, start
                                break
                        if header_index is not None:
                            break
                    if header_index is None or month_start is None:
                        continue
                    header_count += 1
                    indicator_index = month_start - 1
                    for row in table[header_index + 1:]:
                        if len(row) < month_start + 12 or indicator_index < 0:
                            continue
                        indicator_raw = _clean(row[indicator_index])
                        if not indicator_raw:
                            continue
                        indicator = re.sub(r"[¹²³⁴⁵⁶]", "", indicator_raw)
                        indicator = _clean(indicator)
                        if not indicator or indicator.upper() in {
                            "DEPT", "AGENCY/INDICATORS", "BUREAU OF THE CENSUS",
                            "BUREAU OF ECONOMIC ANALYSIS", "BUREAU OF LABOR STATISTICS",
                            "FEDERAL RESERVE BOARD", "ENERGY INFORMATION ADMINISTRATION",
                            "WORLD AGRICULTURAL OUTLOOK BOARD",
                            "NATIONAL AGRICULTURAL STATISTICS SERVICE",
                            "FOREIGN AGRICULTURAL SERVICE",
                        }:
                            continue
                        footnotes = _footnote_ids(indicator_raw)
                        if not any((row[month_start + offset] or "").strip()
                                   not in {"", "-", "--", "—"}
                                   for offset in range(12)):
                            continue
                        release_time = None
                        if 1 in footnotes:
                            release_time = "12:00"
                        elif 2 in footnotes:
                            release_time = "15:00"
                        for offset, month in enumerate(MONTHS, start=1):
                            cell = row[month_start + offset - 1]
                            day_entries, cell_note = _cell_days(cell)
                            for day, period in day_entries:
                                try:
                                    event_date = date(2027, offset, day)
                                except ValueError as exc:
                                    raise OMBUnavailable(
                                        "Invalid calendar date in OMB table"
                                    ) from exc
                                event = {
                                    "source_id": "omb_pfei_2027",
                                    "source_url": source_url,
                                    "pdf_page": page_index,
                                    "table_index": table_index,
                                    "title": indicator,
                                    "date": event_date.isoformat(),
                                    "local_time": release_time,
                                    "timezone": None,
                                    "timestamp": None,
                                    "time_basis": "SOURCE_LOCAL_TIMEZONE_UNSPECIFIED",
                                    "schedule_status": "SCHEDULED",
                                    "footnote_ids": footnotes,
                                    "period_covered": period,
                                    "cell_note": cell_note,
                                }
                                events.append(event)
    except OMBUnavailable:
        raise
    except Exception as exc:
        raise OMBUnavailable("OMB table extraction failed") from exc

    if header_count < 6:
        raise OMBUnavailable("Expected OMB monthly tables were not all extracted")
    if len(events) < 100:
        raise OMBUnavailable("OMB event extraction below minimum completeness guard")
    seen = set()
    for event in events:
        key = (event["pdf_page"], event["table_index"], event["title"],
               event["date"], event["local_time"])
        if key in seen:
            raise OMBUnavailable("Duplicate OMB event identity")
        seen.add(key)
    return events
