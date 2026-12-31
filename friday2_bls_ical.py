"""Strict parser for the official BLS published iCalendar feed.

Extracts source facts only. It does not assign market impact or authorize trading.
Floating local timestamps are rejected unless their TZID is explicit.
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

BLS_ICAL_URL = "https://www.bls.gov/schedule/news_release/bls.ics"
MAX_ICAL_BYTES = 2_000_000


class CalendarUnavailable(ValueError):
    """The source calendar cannot be safely interpreted."""


def _unfold(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    result = []
    for line in lines:
        if line.startswith((" ", "\t")):
            if not result:
                raise CalendarUnavailable("Invalid folded iCalendar line")
            result[-1] += line[1:]
        else:
            result.append(line)
    return result


def _property(line: str):
    if ":" not in line:
        return None, {}, None
    left, value = line.split(":", 1)
    bits = left.split(";")
    name = bits[0].upper()
    params = {}
    for bit in bits[1:]:
        if "=" not in bit:
            raise CalendarUnavailable("Malformed iCalendar property parameter")
        key, val = bit.split("=", 1)
        params[key.upper()] = val.strip('"')
    return name, params, value


def _validate_vtimezone(lines: list[str]) -> dict[str, str]:
    """Validate the BLS US-Eastern VTIMEZONE rules before using IANA ZoneInfo."""
    in_timezone = False
    current_observance = None
    tzid = None
    observances = {}
    timezone_count = 0
    for line in lines:
        if line == "BEGIN:VTIMEZONE":
            if in_timezone:
                raise CalendarUnavailable("Nested VTIMEZONE")
            timezone_count += 1
            in_timezone = True
            continue
        if line == "END:VTIMEZONE":
            if not in_timezone or current_observance is not None:
                raise CalendarUnavailable("Malformed VTIMEZONE boundaries")
            in_timezone = False
            continue
        if not in_timezone:
            continue
        if line in {"BEGIN:DAYLIGHT", "BEGIN:STANDARD"}:
            if current_observance is not None:
                raise CalendarUnavailable("Nested VTIMEZONE observance")
            current_observance = {"_kind": line.split(":", 1)[1]}
            continue
        if line in {"END:DAYLIGHT", "END:STANDARD"}:
            kind = line.split(":", 1)[1]
            if current_observance is None or current_observance.get("_kind") != kind:
                raise CalendarUnavailable("Mismatched VTIMEZONE observance")
            if kind in observances:
                raise CalendarUnavailable("Duplicate VTIMEZONE observance")
            observances[kind] = current_observance
            current_observance = None
            continue
        name, _params, value = _property(line)
        if name == "TZID":
            if tzid is not None:
                raise CalendarUnavailable("Duplicate VTIMEZONE TZID")
            tzid = value
        elif current_observance is not None and name:
            if name in current_observance:
                raise CalendarUnavailable("Duplicate VTIMEZONE property")
            current_observance[name] = value

    if in_timezone or current_observance is not None:
        raise CalendarUnavailable("Unterminated VTIMEZONE")
    if timezone_count == 0:
        return {}
    if timezone_count != 1 or tzid != "US-Eastern":
        raise CalendarUnavailable("Unsupported BLS VTIMEZONE identifier")
    expected = {
        "DAYLIGHT": {
            "DTSTART": "20070311T020000",
            "RRULE": "FREQ=YEARLY;BYMONTH=3;BYDAY=2SU",
            "TZOFFSETFROM": "-0500",
            "TZOFFSETTO": "-0400",
        },
        "STANDARD": {
            "DTSTART": "20071104T020000",
            "RRULE": "FREQ=YEARLY;BYMONTH=11;BYDAY=1SU",
            "TZOFFSETFROM": "-0400",
            "TZOFFSETTO": "-0500",
        },
    }
    if set(observances) != set(expected):
        raise CalendarUnavailable("BLS VTIMEZONE must define STANDARD and DAYLIGHT")
    for kind, required in expected.items():
        actual = observances[kind]
        if any(actual.get(key) != value for key, value in required.items()):
            raise CalendarUnavailable("BLS VTIMEZONE transition rules changed")
    return {"US-Eastern": "America/New_York"}


def _parse_start(params: dict, value: str,
                 timezone_aliases: dict[str, str] | None = None) -> dict:
    value_type = params.get("VALUE", "").upper()
    if value_type == "DATE" or (len(value) == 8 and value.isdigit()):
        try:
            parsed = datetime.strptime(value, "%Y%m%d").date()
        except ValueError as exc:
            raise CalendarUnavailable("Invalid date-only DTSTART") from exc
        return {"date": parsed.isoformat(), "timestamp": None,
                "date_only": True, "timezone": None}
    is_utc = value.endswith("Z")
    datetime_value = value[:-1] if is_utc else value
    try:
        parsed = datetime.strptime(datetime_value, "%Y%m%dT%H%M%S")
    except ValueError as exc:
        raise CalendarUnavailable("Unsupported or invalid DTSTART format") from exc
    if is_utc:
        parsed = parsed.replace(tzinfo=timezone.utc)
        zone_name = "UTC"
    else:
        zone_name = params.get("TZID")
        if not zone_name:
            raise CalendarUnavailable("Floating DTSTART has no explicit timezone")
        # The BLS alias is accepted only after its embedded VTIMEZONE has
        # been checked against the documented transition rules above.
        aliases = timezone_aliases or {}
        if zone_name == "US-Eastern" and zone_name not in aliases:
            raise CalendarUnavailable("US-Eastern DTSTART lacks verified VTIMEZONE")
        zone_lookup = aliases.get(zone_name, zone_name)
        try:
            zone = ZoneInfo(zone_lookup)
        except ZoneInfoNotFoundError as exc:
            raise CalendarUnavailable("Unknown DTSTART timezone") from exc
        valid_offsets = set()
        for fold in (0, 1):
            candidate = parsed.replace(tzinfo=zone, fold=fold)
            round_trip = candidate.astimezone(timezone.utc).astimezone(zone)
            if round_trip.replace(tzinfo=None) == parsed:
                valid_offsets.add(candidate.utcoffset())
        if not valid_offsets:
            raise CalendarUnavailable("Nonexistent local DTSTART at timezone transition")
        if len(valid_offsets) > 1:
            raise CalendarUnavailable("Ambiguous local DTSTART lacks fold disambiguation")
        parsed = parsed.replace(tzinfo=zone)
    return {"date": parsed.date().isoformat(),
            "timestamp": int(parsed.timestamp()), "date_only": False,
            "timezone": zone_name}


def parse_bls_ical(raw: bytes) -> list[dict]:
    """Parse BLS iCalendar VEVENT entries; malformed/incomplete entries fail closed."""
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_ICAL_BYTES:
        raise CalendarUnavailable("iCalendar payload missing or exceeds size limit")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CalendarUnavailable("iCalendar payload is not UTF-8") from exc
    if "BEGIN:VCALENDAR" not in text or "END:VCALENDAR" not in text:
        raise CalendarUnavailable("Missing VCALENDAR boundaries")
    lines = _unfold(text)
    timezone_aliases = _validate_vtimezone(lines)
    events, current = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            if current is not None:
                raise CalendarUnavailable("Nested VEVENT")
            current = {}
            continue
        if line == "END:VEVENT":
            if current is None:
                raise CalendarUnavailable("Unexpected END:VEVENT")
            if not current.get("summary") or not current.get("start"):
                raise CalendarUnavailable("VEVENT missing SUMMARY or DTSTART")
            events.append({**current["start"], "title": current["summary"],
                           "uid": current.get("uid"), "status": current.get("status", "CONFIRMED"),
                           "source_id": "bls_official_ical", "source_url": BLS_ICAL_URL})
            current = None
            continue
        if current is None:
            continue
        name, params, value = _property(line)
        if name in {"RRULE", "RDATE", "EXDATE", "RECURRENCE-ID"}:
            raise CalendarUnavailable("VEVENT recurrence/exception requires expansion support")
        if name == "SUMMARY":
            current["summary"] = value.strip()
        elif name == "UID":
            current["uid"] = value.strip()
        elif name == "STATUS":
            current["status"] = value.strip().upper()
        elif name == "DTSTART":
            current["start"] = _parse_start(params, value.strip(), timezone_aliases)
    if current is not None:
        raise CalendarUnavailable("Unterminated VEVENT")
    if not events:
        raise CalendarUnavailable("No events extracted from BLS calendar")
    seen = set()
    for event in events:
        key = event.get("uid") or (event["title"], event["date"], event["timestamp"])
        if key in seen:
            raise CalendarUnavailable("Duplicate event identity in BLS calendar")
        seen.add(key)
    return events
