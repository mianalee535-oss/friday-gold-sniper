"""Limited-field parsers for official BEA and Census schedule snapshots.

Times remain source-local unless an exact release family has an official timezone
attestation. Unverified times receive no UTC timestamp, impact rating, or trade
clearance.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


class ScheduleUnavailable(ValueError):
    """An official schedule snapshot cannot be safely parsed."""


_TAG = re.compile(r"<[^>]+>")


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", value))).strip()


def _rows(source: str):
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr\s*>", source, flags=re.I | re.S):
        cells = re.findall(r"<td\b([^>]*)>(.*?)</td\s*>", row, flags=re.I | re.S)
        yield cells


def _unique(events: list[dict], source_id: str) -> list[dict]:
    if not events:
        raise ScheduleUnavailable(source_id + " contains no supported schedule rows")
    seen = set()
    for event in events:
        key = (event["title"], event["date"], event["local_time"])
        if key in seen:
            raise ScheduleUnavailable(source_id + " contains duplicate event identities")
        seen.add(key)
    return events


_CENSUS_EASTERN_ATTESTATIONS = {
    "U.S. International Trade in Goods and Services": {
        "expected_time": "08:30",
        "evidence_url": "https://www.census.gov/foreign-trade/schedule.html",
        "scope": "FT900 U.S. International Trade in Goods and Services releases; all releases at 8:30am Eastern",
    },
    "Advance Economic Indicators Report (International Trade, Retail, & Wholesale)": {
        "expected_time": "08:30",
        "evidence_url": "https://www.census.gov/foreign-trade/schedule.html",
        "scope": "Advance Economic Indicators releases; all releases at 8:30am Eastern",
    },
    "Preliminary U.S. Imports for Consumption of Steel Products": {
        "expected_time": "10:00",
        "evidence_url": "https://www.census.gov/foreign-trade/schedule.html",
        "scope": "FT900a preliminary steel imports releases; all releases at 10:00am Eastern",
    },
}


def _census_timezone_attestation(title: str, local_dt: datetime,
                                 source_url: str) -> dict | None:
    """Attest Eastern time only for exact Census release families and source URL."""
    if source_url != "https://www.census.gov/economic-indicators/calendar-listview.html":
        return None
    rule = _CENSUS_EASTERN_ATTESTATIONS.get(title)
    if rule is None:
        return None
    if local_dt.strftime("%H:%M") != rule["expected_time"]:
        raise ScheduleUnavailable("Census release time conflicts with its official timezone attestation")
    zone = ZoneInfo("America/New_York")
    aware = local_dt.replace(tzinfo=zone)
    round_trip = aware.astimezone(timezone.utc).astimezone(zone)
    if round_trip.replace(tzinfo=None) != local_dt:
        raise ScheduleUnavailable("Census Eastern release time is invalid at timezone transition")
    return {
        "timezone": "America/New_York",
        "timestamp": int(aware.timestamp()),
        "time_basis": "OFFICIAL_SOURCE_EASTERN_TIME",
        "evidence_url": rule["evidence_url"],
        "scope": rule["scope"],
    }


def parse_bea_schedule(raw: bytes, source_url: str) -> list[dict]:
    """Parse BEA's release-schedule table without inventing a timezone."""
    if not isinstance(raw, bytes) or not raw or len(raw) > 8_000_000:
        raise ScheduleUnavailable("BEA snapshot missing or exceeds size limit")
    try:
        source = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ScheduleUnavailable("BEA snapshot is not UTF-8") from exc
    year_match = re.search(r"Year\s+(20\d{2})", source, flags=re.I)
    if not year_match:
        raise ScheduleUnavailable("BEA schedule year header unavailable")
    year = int(year_match.group(1))
    events = []
    for cells in _rows(source):
        date_cell = next((body for attrs, body in cells
                          if "scheduled-date" in attrs.lower()), None)
        title_cell = next((body for attrs, body in cells
                           if "release-title" in attrs.lower()), None)
        if date_cell is None or title_cell is None:
            continue
        date_match = re.search(r"<div\b[^>]*class=[\"']release-date[\"'][^>]*>(.*?)</div>",
                                date_cell, flags=re.I | re.S)
        date_text = _clean(date_match.group(1)) if date_match else ""
        title = _clean(title_cell)
        if not title:
            raise ScheduleUnavailable("BEA row missing release title")
        schedule_status = "SCHEDULED"
        if not date_text and "to be announced" in _clean(date_cell).lower():
            date_value = None
            schedule_status = "TENTATIVE_DATE_UNAVAILABLE"
        elif date_text:
            try:
                date_value = datetime.strptime(date_text + " " + str(year), "%B %d %Y").date()
            except ValueError as exc:
                raise ScheduleUnavailable("Unsupported BEA release date format") from exc
        else:
            raise ScheduleUnavailable("BEA row missing release date")
        time_match = re.search(r"<small\b[^>]*>(.*?)</small>", date_cell, flags=re.I | re.S)
        local_time = _clean(time_match.group(1)) if time_match else None
        if local_time and local_time.lower().startswith("to be announced"):
            local_time = None
        events.append({
            "source_id": "bea_schedule_2027",
            "source_url": source_url,
            "title": title,
            "date": date_value.isoformat() if date_value else None,
            "local_time": local_time,
            "timezone": None,
            "timestamp": None,
            "time_basis": "SOURCE_LOCAL_TIMEZONE_UNSPECIFIED",
            "schedule_status": schedule_status,
        })
    return _unique(events, "BEA schedule")


def parse_census_schedule(raw: bytes, source_url: str) -> list[dict]:
    """Parse Census rows; timezone is assigned only to exact officially attested release families."""
    if not isinstance(raw, bytes) or not raw or len(raw) > 8_000_000:
        raise ScheduleUnavailable("Census snapshot missing or exceeds size limit")
    try:
        source = raw.decode("iso-8859-1")
    except UnicodeDecodeError as exc:
        raise ScheduleUnavailable("Census snapshot cannot be decoded") from exc
    events = []
    for cells in _rows(source):
        if len(cells) < 3:
            continue
        title = _clean(cells[0][1])
        date_attrs, date_body = cells[1]
        key_match = re.search(r"sorttable_customkey=[\"'](\d{12})[\"']",
                              date_attrs, flags=re.I)
        if not title or not key_match:
            continue
        try:
            local_dt = datetime.strptime(key_match.group(1), "%Y%m%d%H%M")
        except ValueError as exc:
            raise ScheduleUnavailable("Invalid Census release sort key") from exc
        display_time = _clean(cells[2][1])
        if display_time:
            try:
                parsed_display = datetime.strptime(display_time, "%I:%M %p").time()
            except ValueError as exc:
                raise ScheduleUnavailable("Unsupported Census local time format") from exc
            if parsed_display.strftime("%H:%M") != local_dt.strftime("%H:%M"):
                raise ScheduleUnavailable("Census display time conflicts with sort key")
        period = _clean(cells[3][1]) if len(cells) > 3 else None
        timezone_attestation = _census_timezone_attestation(title, local_dt, source_url)
        events.append({
            "source_id": "census_schedule_2027",
            "source_url": source_url,
            "title": title,
            "date": local_dt.date().isoformat(),
            "local_time": local_dt.strftime("%H:%M"),
            "timezone": timezone_attestation["timezone"] if timezone_attestation else None,
            "timestamp": timezone_attestation["timestamp"] if timezone_attestation else None,
            "period_covered": period or None,
            "time_basis": (timezone_attestation["time_basis"] if timezone_attestation
                           else "SOURCE_LOCAL_TIMEZONE_UNSPECIFIED"),
            "timezone_attestation": timezone_attestation,
        })
    return _unique(events, "Census schedule")
