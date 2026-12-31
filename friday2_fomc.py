"""Strict parser for the official Federal Reserve 2027 FOMC schedule."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

FOMC_CALENDAR_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
FOMC_REVISION_URL = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm"
FOMC_TIME_POLICY_URL = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20250905a.htm"
MAX_FOMC_BYTES = 2_000_000
MONTHS = {
    "January": 1, "February": 2, "March": 3, "April": 4,
    "May": 5, "June": 6, "July": 7, "August": 8,
    "September": 9, "October": 10, "November": 11, "December": 12,
}


class FOMCUnavailable(ValueError):
    """The official FOMC schedule or timing policy cannot be safely interpreted."""


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"h1", "h2", "h3", "h4", "h5", "p", "li", "br", "tr", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in {"h1", "h2", "h3", "h4", "h5", "p", "li", "tr", "div"}:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def _text(raw: bytes) -> str:
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_FOMC_BYTES:
        raise FOMCUnavailable("FOMC HTML source missing or exceeds size limit")
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FOMCUnavailable("FOMC HTML is not UTF-8") from exc
    if "<html" not in decoded[:512].lower() and "<!doctype html" not in decoded[:512].lower():
        raise FOMCUnavailable("FOMC source is not an HTML document")
    parser = _TextExtractor()
    parser.feed(decoded)
    parser.close()
    return "\n".join(re.sub(r"\s+", " ", part).strip()
                     for part in parser.parts if part.strip())


def _local_timestamp(day: date, clock: time) -> int:
    zone = ZoneInfo("America/New_York")
    local = datetime.combine(day, clock)
    aware = local.replace(tzinfo=zone)
    round_trip = aware.astimezone(timezone.utc).astimezone(zone)
    if round_trip.replace(tzinfo=None) != local:
        raise FOMCUnavailable("FOMC local release time is invalid at timezone transition")
    return int(aware.timestamp())


def parse_fomc_calendar(
    calendar_raw: bytes,
    calendar_url: str = FOMC_CALENDAR_URL,
    revision_raw: bytes | None = None,
    revision_url: str = FOMC_REVISION_URL,
    time_policy_raw: bytes | None = None,
    time_policy_url: str = FOMC_TIME_POLICY_URL,
) -> list[dict]:
    """Extract 2027 FOMC statements and press conferences using two independent official attestations."""
    if calendar_url != FOMC_CALENDAR_URL or revision_url != FOMC_REVISION_URL or time_policy_url != FOMC_TIME_POLICY_URL:
        raise FOMCUnavailable("FOMC source URL does not match the attested official sources")
    calendar_text = _text(calendar_raw)
    revision_text = _text(revision_raw) if revision_raw is not None else ""
    policy_text = _text(time_policy_raw) if time_policy_raw is not None else ""
    calendar_flat = " ".join(calendar_text.split())
    revision_flat = " ".join(revision_text.split())
    policy_flat = " ".join(policy_text.split())
    if "2027 FOMC Meetings" not in calendar_flat:
        raise FOMCUnavailable("2027 FOMC calendar section missing")
    if "tentative until confirmed at the meeting immediately preceding it" not in calendar_flat:
        raise FOMCUnavailable("FOMC tentative-status note missing")
    if "revised tentative schedule" not in revision_flat.lower():
        raise FOMCUnavailable("2027 revised FOMC schedule attestation missing")
    if "except the October 26-27 meeting" not in revision_flat:
        raise FOMCUnavailable("October strategy-meeting exception not verified")
    if "second day of each meeting" not in revision_flat:
        raise FOMCUnavailable("FOMC decision-day rule not verified")
    if "2 p.m. Eastern Time on the second day of each regularly scheduled meeting" not in policy_flat:
        raise FOMCUnavailable("FOMC policy-statement Eastern time rule missing")
    if "2:30 p.m. Eastern Time the same day" not in policy_flat:
        raise FOMCUnavailable("FOMC press-conference Eastern time rule missing")

    lines = calendar_text.splitlines()
    try:
        start = lines.index("2027 FOMC Meetings") + 1
    except ValueError as exc:
        raise FOMCUnavailable("2027 FOMC section boundary unavailable") from exc
    section = []
    for line in lines[start:]:
        if line == "Back to Top" or line.startswith("Last Update:"):
            break
        section.append(line)

    meetings = []
    for index, line in enumerate(section):
        if line not in MONTHS:
            continue
        next_index = index + 1
        while next_index < len(section) and not section[next_index]:
            next_index += 1
        if next_index >= len(section):
            continue
        match = re.fullmatch(r"(\d{1,2})\s*-\s*(\d{1,2})(\*)?", section[next_index])
        if not match:
            continue
        following = section[next_index + 1:]
        next_month = next((i for i, value in enumerate(following)
                           if value in MONTHS), len(following))
        notes = following[:next_month]
        strategy_only = "Monetary Policy Strategy Meeting" in notes
        month = MONTHS[line]
        first_day, second_day = int(match.group(1)), int(match.group(2))
        try:
            first_date = date(2027, month, first_day)
            second_date = date(2027, month, second_day)
        except ValueError as exc:
            raise FOMCUnavailable("Invalid FOMC meeting date") from exc
        if second_day <= first_day:
            raise FOMCUnavailable("FOMC meeting range is not chronological")
        meetings.append({
            "month_name": line,
            "start_date": first_date,
            "end_date": second_date,
            "strategy_only": strategy_only,
            "sep_associated": bool(match.group(3)),
        })

    expected_months = ["January", "March", "April", "June", "July",
                       "September", "October", "November"]
    if [meeting["month_name"] for meeting in meetings] != expected_months:
        raise FOMCUnavailable("2027 FOMC meeting month/date structure changed")
    strategy_meetings = [meeting for meeting in meetings if meeting["strategy_only"]]
    if len(strategy_meetings) != 1 or strategy_meetings[0]["month_name"] != "October":
        raise FOMCUnavailable("2027 October strategy-only meeting classification unavailable")

    for meeting in meetings:
        expected_fragment = (
            f'{meeting["month_name"]} {meeting["start_date"].day}-'
            f'{meeting["end_date"].day}'
        )
        if expected_fragment not in revision_flat:
            raise FOMCUnavailable("Calendar and revised FOMC schedule dates conflict")

    events = []
    for meeting in meetings:
        start_date = meeting["start_date"].isoformat()
        end_date = meeting["end_date"].isoformat()
        meeting_id = f"FOMC-2027-{start_date}-{end_date}"
        if meeting["strategy_only"]:
            events.append({
                "source_id": "fed_fomc_calendar_2027",
                "source_url": calendar_url,
                "title": "FOMC Monetary Policy Strategy Meeting",
                "date": start_date,
                "end_date": end_date,
                "local_time": None,
                "timezone": None,
                "timestamp": None,
                "time_basis": "DATE_RANGE_TIME_UNSPECIFIED",
                "schedule_status": "TENTATIVE",
                "meeting_type": "STRATEGY_ONLY",
                "meeting_id": meeting_id,
                "sep_associated": meeting["sep_associated"],
                "timezone_attestation": None,
            })
            continue
        decision_date = meeting["end_date"]
        common = {
            "source_id": "fed_fomc_calendar_2027",
            "source_url": calendar_url,
            "date": decision_date.isoformat(),
            "end_date": None,
            "timezone": "America/New_York",
            "time_basis": "OFFICIAL_SOURCE_EASTERN_TIME",
            "schedule_status": "TENTATIVE",
            "meeting_type": "REGULAR_POLICY_MEETING",
            "meeting_id": meeting_id,
            "meeting_start_date": start_date,
            "meeting_end_date": end_date,
            "sep_associated": meeting["sep_associated"],
            "timezone_attestation": {
                "schedule_evidence_url": calendar_url,
                "revision_evidence_url": revision_url,
                "time_policy_evidence_url": time_policy_url,
                "scope": "Regular 2027 FOMC policy meetings only; statement on second day at 2pm Eastern and press conference at 2:30pm Eastern",
            },
        }
        for title, clock in (
            ("FOMC Policy Statement", time(14, 0)),
            ("FOMC Press Conference", time(14, 30)),
        ):
            events.append({
                **common,
                "title": title,
                "local_time": clock.strftime("%H:%M"),
                "timestamp": _local_timestamp(decision_date, clock),
            })
    if len(events) != 15:
        raise FOMCUnavailable("Unexpected 2027 FOMC event count")
    return events
