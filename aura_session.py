"""A.U.R.A. fail-closed market-session schedule validator.

The caller must supply a provenance-tagged schedule snapshot. This module
validates freshness, instrument, timezone and session windows; it does not
fetch, authenticate, or invent exchange calendars.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Mapping


@dataclass(frozen=True)
class SessionReport:
    state: str
    instrument: str | None
    is_open: bool | None
    session: str | None
    local_time: str | None
    source_id: str | None
    reason: str
    research_only: bool = True


def _parse_aware(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None
    try:
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed
    except (ValueError, OverflowError):
        return None


def _valid_hhmm(value):
    return isinstance(value, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value)


def verify_session_schedule(as_of: str, instrument: str,
                            schedule: Mapping) -> SessionReport:
    """Verify whether the supplied schedule says the instrument is in session."""
    if not isinstance(schedule, Mapping):
        return SessionReport("UNAVAILABLE", instrument if isinstance(instrument, str) else None,
                             None, None, None, None, "Session schedule is missing or malformed.")
    source_id = schedule.get("source_id")
    if schedule.get("source_status") != "VERIFIED" or not isinstance(source_id, str) or not source_id.strip():
        return SessionReport("UNAVAILABLE", instrument if isinstance(instrument, str) else None,
                             None, None, None, source_id if isinstance(source_id, str) else None,
                             "Schedule provenance is not independently marked verified.")
    version = schedule.get("version")
    if not isinstance(version, str) or not version.strip():
        return SessionReport("UNAVAILABLE", instrument if isinstance(instrument, str) else None,
                             None, None, None, source_id,
                             "Schedule version is missing.")
    if not isinstance(instrument, str) or not instrument.strip() or schedule.get("instrument") != instrument:
        return SessionReport("UNAVAILABLE", instrument if isinstance(instrument, str) else None,
                             None, None, None, source_id, "Schedule instrument does not match.")
    now = _parse_aware(as_of)
    published = _parse_aware(schedule.get("published_at"))
    if now is None or published is None or published > now:
        return SessionReport("UNAVAILABLE", instrument, None, None, None, source_id,
                             "Current time or schedule publication timestamp is invalid.")
    max_age = schedule.get("max_age_seconds", 604800)
    if isinstance(max_age, bool) or not isinstance(max_age, int) or max_age <= 0:
        return SessionReport("UNAVAILABLE", instrument, None, None, None, source_id,
                             "Schedule freshness limit is invalid.")
    if (now - published).total_seconds() > max_age:
        return SessionReport("UNAVAILABLE", instrument, None, None, None, source_id,
                             "Schedule snapshot is stale.")
    try:
        zone = ZoneInfo(schedule.get("timezone"))
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        return SessionReport("UNAVAILABLE", instrument, None, None, None, source_id,
                             "Schedule timezone is invalid.")
    valid_from = schedule.get("valid_from")
    valid_until = schedule.get("valid_until")
    try:
        first = date.fromisoformat(valid_from)
        last = date.fromisoformat(valid_until)
    except (TypeError, ValueError):
        return SessionReport("UNAVAILABLE", instrument, None, None, None, source_id,
                             "Schedule validity dates are invalid.")
    try:
        local = now.astimezone(zone)
    except (ValueError, OverflowError):
        return SessionReport("UNAVAILABLE", instrument, None, None, None, source_id,
                             "Current time cannot be represented in the schedule timezone.")
    if first > last or not first <= local.date() <= last:
        return SessionReport("UNAVAILABLE", instrument, None, None, local.isoformat(), source_id,
                             "Schedule is outside its declared validity period.")
    holidays = schedule.get("holidays", [])
    if (not isinstance(holidays, list)
            or any(not isinstance(x, str) for x in holidays)):
        return SessionReport("UNAVAILABLE", instrument, None, None, local.isoformat(), source_id,
                             "Holiday list is malformed.")
    try:
        holiday_dates = {date.fromisoformat(x) for x in holidays}
    except ValueError:
        return SessionReport("UNAVAILABLE", instrument, None, None, local.isoformat(), source_id,
                             "Holiday date is malformed.")
    if local.date() in holiday_dates:
        return SessionReport("VERIFIED", instrument, False, None, local.isoformat(), source_id,
                             "Declared market holiday; no session is open.")

    weekly = schedule.get("weekly_sessions")
    required_days = {str(i) for i in range(7)}
    if not isinstance(weekly, Mapping) or set(weekly) != required_days:
        return SessionReport("UNAVAILABLE", instrument, None, None, local.isoformat(), source_id,
                             "Weekly schedule must explicitly define all seven weekdays.")
    parsed_sessions = {}
    for day, sessions in weekly.items():
        if not isinstance(sessions, list):
            return SessionReport("UNAVAILABLE", instrument, None, None, local.isoformat(), source_id,
                                 f"Weekday {day} session list is malformed.")
        parsed_sessions[day] = []
        names = set()
        for item in sessions:
            if (not isinstance(item, Mapping) or set(item) != {"name", "open", "close"}
                    or not isinstance(item.get("name"), str) or not item["name"].strip()
                    or not _valid_hhmm(item.get("open")) or not _valid_hhmm(item.get("close"))
                    or item["open"] == item["close"] or item["name"] in names):
                return SessionReport("UNAVAILABLE", instrument, None, None, local.isoformat(), source_id,
                                     f"Weekday {day} contains an invalid or duplicate session.")
            names.add(item["name"])
            parsed_sessions[day].append(item)

    current_day = str(local.weekday())
    previous_day = str((local.weekday() - 1) % 7)
    current_time = local.time().replace(tzinfo=None)
    active = []
    for item in parsed_sessions[current_day]:
        start = time.fromisoformat(item["open"])
        end = time.fromisoformat(item["close"])
        if start < end and start <= current_time < end:
            active.append(item["name"])
        elif start > end and current_time >= start:
            active.append(item["name"])
    previous_date = local.date() - timedelta(days=1)
    if first <= previous_date <= last:
        for item in parsed_sessions[previous_day]:
            start = time.fromisoformat(item["open"])
            end = time.fromisoformat(item["close"])
            if start > end and current_time < end:
                active.append(item["name"])
    if len(active) > 1:
        return SessionReport("CONFLICT", instrument, None, None, local.isoformat(), source_id,
                             "Overlapping session windows require schedule review.")
    if active:
        return SessionReport("VERIFIED", instrument, True, active[0], local.isoformat(), source_id,
                             "Supplied verified schedule places the instrument inside a session.")
    return SessionReport("VERIFIED", instrument, False, None, local.isoformat(), source_id,
                         "Supplied verified schedule places the instrument outside all sessions.")
