"""Provenance-preserving reconciliation for official economic calendar events.

This module never merges uncertain cross-source matches or infers timezone/impact.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date


class ReconciliationUnavailable(ValueError):
    """Input provenance or event data cannot be safely reconciled."""


def _title_key(value: str) -> str:
    return re.sub(r"\\s+", " ", value).strip().casefold()


def reconcile_event_sources(payloads: dict) -> dict:
    """Combine source payloads while flagging, never silently merging, possible matches."""
    if not isinstance(payloads, dict) or not payloads:
        raise ReconciliationUnavailable("No source payloads supplied")
    records = []
    source_ids = set()
    for source_id, payload in payloads.items():
        if not isinstance(source_id, str) or not isinstance(payload, dict):
            raise ReconciliationUnavailable("Invalid source payload")
        if payload.get("source_id") != source_id:
            raise ReconciliationUnavailable("Source identity mismatch")
        digest = payload.get("source_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ReconciliationUnavailable("Missing or invalid source SHA256")
        events = payload.get("events")
        if not isinstance(events, list) or not events:
            raise ReconciliationUnavailable("Source event list missing or empty")
        source_ids.add(source_id)
        for event in events:
            if not isinstance(event, dict) or event.get("source_id") != source_id:
                raise ReconciliationUnavailable("Event source identity mismatch")
            title = event.get("title")
            event_date = event.get("date")
            if not isinstance(title, str) or not title.strip():
                raise ReconciliationUnavailable("Event title missing")
            if event_date is not None:
                try:
                    date.fromisoformat(event_date)
                except (TypeError, ValueError) as exc:
                    raise ReconciliationUnavailable("Invalid event date") from exc
            record = dict(event)
            record["source_sha256"] = digest
            record["reconciliation_flags"] = []
            records.append(record)

    groups = defaultdict(list)
    for index, event in enumerate(records):
        if event.get("date") is not None:
            groups((_title_key(event["title"]), event["date"])).append(index)

    possible_match_groups = []
    for (title, event_date), indexes in groups.items():
        distinct_sources = sorted({records[index]["source_id"] for index in indexes})
        if len(distinct_sources) < 2:
            continue
        time_bases = {
            (records[index].get("timezone"), records[index].get("time_basis"))
            for index in indexes
        }
        for index in indexes:
            records[index]["reconciliation_flags"].append("POSSIBLE_CROSS_SOURCE_MATCH")
            if len(time_bases) > 1 or any(records[i].get("timestamp") is None for i in indexes):
                records[index]["reconciliation_flags"].append("TIME_BASIS_NOT_COMPARABLE")
        possible_match_groups.append({
            "title_key": title,
            "date": event_date,
            "source_ids": distinct_sources,
            "record_count": len(indexes),
            "decision": "PRESERVE_ALL_RECORDS_NO_AUTOMATIC_DEDUP",
        })

    records.sort(key=lambda event: (
        event.get("date") is None,
        event.get("date") or "9999-12-31",
        event["source_id"],
        _title_key(event["title"]),
        event.get("local_time") or "",
    ))
    return {
        "schema_version": 1,
        "source_ids": sorted(source_ids),
        "source_count": len(source_ids),
        "event_count": len(records),
        "events": records,
        "possible_cross_source_matches": possible_match_groups,
        "deduplication": "NONE_UNCERTAIN_MATCHES_PRESERVED",
        "coverage_claim": "NO_COMPLETENESS_CLAIM",
        "trading_clearance": "NEVER_GRANTED",
    }
