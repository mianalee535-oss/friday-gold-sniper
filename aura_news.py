"""A.U.R.A. fail-closed high-impact news blackout validator.

Consumes a provenance-tagged event-feed snapshot supplied by an upstream
provider. It does not fetch news, infer event impact, or promise feed coverage.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping


_IMPACT = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


@dataclass(frozen=True)
class NewsRiskReport:
    state: str
    instrument: str | None
    blocked: bool | None
    active_event_ids: tuple[str, ...]
    source_id: str | None
    reason: str
    research_only: bool = True


def _aware(value):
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


def verify_news_risk(as_of: str, instrument: str, feed: Mapping,
                     minimum_impact: str = "HIGH") -> NewsRiskReport:
    """Check whether a trusted, fresh event snapshot has an active blackout."""
    if not isinstance(minimum_impact, str) or minimum_impact not in _IMPACT:
        return NewsRiskReport("UNAVAILABLE", instrument if isinstance(instrument, str) else None,
                              None, (), None, "Minimum impact threshold is invalid.")
    if not isinstance(feed, Mapping):
        return NewsRiskReport("UNAVAILABLE", instrument if isinstance(instrument, str) else None,
                              None, (), None, "News feed snapshot is missing.")
    source_id = feed.get("source_id")
    if (feed.get("source_status") != "VERIFIED"
            or not isinstance(source_id, str) or not source_id.strip()
            or not isinstance(feed.get("version"), str) or not feed["version"].strip()):
        return NewsRiskReport("UNAVAILABLE", instrument if isinstance(instrument, str) else None,
                              None, (), source_id if isinstance(source_id, str) else None,
                              "News source provenance or version is not verified.")
    if not isinstance(instrument, str) or not instrument.strip():
        return NewsRiskReport("UNAVAILABLE", None, None, (), source_id,
                              "Instrument identity is missing.")
    scope = feed.get("instrument_scope")
    if (not isinstance(scope, list) or not scope
            or any(not isinstance(x, str) or not x.strip() for x in scope)
            or (instrument not in scope and "*" not in scope)):
        return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                              "News feed does not explicitly cover this instrument.")
    now = _aware(as_of)
    published = _aware(feed.get("published_at"))
    if now is None or published is None or published > now:
        return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                              "Current time or feed publication timestamp is invalid.")
    max_age = feed.get("max_age_seconds", 900)
    if isinstance(max_age, bool) or not isinstance(max_age, int) or max_age <= 0:
        return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                              "News freshness limit is invalid.")
    if (now - published).total_seconds() > max_age:
        return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                              "News feed snapshot is stale.")
    events = feed.get("events")
    if not isinstance(events, list):
        return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                              "News events collection is malformed.")
    seen = set()
    active = []
    for index, event in enumerate(events):
        if not isinstance(event, Mapping):
            return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                                  f"News event {index} is malformed.")
        event_id = event.get("event_id")
        title = event.get("title")
        impact = event.get("impact")
        scheduled = _aware(event.get("scheduled_at"))
        affected = event.get("affected_instruments")
        before = event.get("blackout_before_seconds")
        after = event.get("blackout_after_seconds")
        if (not isinstance(event_id, str) or not event_id.strip() or event_id in seen
                or not isinstance(title, str) or not title.strip()
                or not isinstance(impact, str) or impact not in _IMPACT
                or scheduled is None
                or not isinstance(affected, list) or not affected
                or any(not isinstance(x, str) or not x.strip() for x in affected)
                or isinstance(before, bool) or not isinstance(before, int) or before < 0
                or isinstance(after, bool) or not isinstance(after, int) or after < 0):
            return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                                  f"News event {index} failed validation.")
        seen.add(event_id)
        relevant = instrument in affected or "*" in affected
        if not relevant or _IMPACT[impact] < _IMPACT[minimum_impact]:
            continue
        try:
            start = scheduled - timedelta(seconds=before)
            end = scheduled + timedelta(seconds=after)
        except (OverflowError, ValueError):
            return NewsRiskReport("UNAVAILABLE", instrument, None, (), source_id,
                                  f"News event {index} blackout window is out of range.")
        if start <= now <= end:
            active.append(event_id)
    if active:
        return NewsRiskReport("VERIFIED", instrument, True, tuple(sorted(active)), source_id,
                              "One or more relevant events are inside the configured blackout window.")
    return NewsRiskReport("VERIFIED", instrument, False, (), source_id,
                          "No relevant event is inside the configured blackout window.")
