"""Archive raw official US economic-release schedule sources for audit.

This module deliberately does not parse events or declare a calendar complete.
A missing, stale, redirected-off-domain, oversized or failed source is UNAVAILABLE.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


SOURCES = {
    "bls_schedule_2027": {
        "url": "https://www.bls.gov/schedule/2027/",
        "host": "www.bls.gov",
        "scope": "BLS published release schedule only",
        "kind": "html",
    },
    "bls_official_ical": {
        "url": "https://www.bls.gov/schedule/news_release/bls.ics",
        "host": "www.bls.gov",
        "scope": "BLS official iCalendar feed; most national-office releases only",
        "kind": "ical",
    },
    "bea_schedule_2027": {
        "url": "https://www.bea.gov/news/schedule/next-year",
        "host": "www.bea.gov",
        "scope": "BEA published release schedule only",
        "kind": "html",
    },
    "census_schedule_2027": {
        "url": "https://www.census.gov/economic-indicators/calendar-listview.html",
        "host": "www.census.gov",
        "scope": "Census economic indicator schedule only",
        "kind": "html",
    },
    "omb_pfei_2027": {
        "url": "https://www.whitehouse.gov/wp-content/uploads/2026/10/FY2027-PFEI.pdf",
        "host": "www.whitehouse.gov",
        "scope": "OMB principal federal economic indicators schedule only",
        "kind": "pdf",
    },
    "fed_fomc_calendar_2027": {
        "url": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
        "host": "www.federalreserve.gov",
        "scope": "FOMC 2027 meeting dates and official calendar entries",
        "kind": "html",
    },
    "fed_fomc_2027_revision": {
        "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm",
        "host": "www.federalreserve.gov",
        "scope": "Revised tentative 2027 FOMC meeting schedule and October strategy-only exception",
        "kind": "html",
    },
    "fed_fomc_release_time_policy": {
        "url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20250905a.htm",
        "host": "www.federalreserve.gov",
        "scope": "Official standard statement and press-conference Eastern-time policy for regular FOMC meetings",
        "kind": "html",
    },
}
MAX_SOURCE_BYTES = 8_000_000
DEFAULT_TIMEOUT_SECONDS = 20


def _safe_content_type(value: str, kind: str) -> bool:
    value = (value or "").lower()
    if kind == "html":
        return "text/html" in value
    if kind == "pdf":
        return "application/pdf" in value
    if kind == "ical":
        return "text/calendar" in value or "application/octet-stream" in value
    return False


def fetch_source(name: str, spec: dict, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                 opener=None, fetched_at: datetime | None = None) -> tuple[dict, bytes | None]:
    """Fetch one allowlisted source and return manifest row plus raw bytes."""
    now = fetched_at or datetime.now(timezone.utc)
    row = {
        "source_id": name,
        "url": spec["url"],
        "scope": spec["scope"],
        "fetched_at": now.astimezone(timezone.utc).isoformat(),
        "status": "UNAVAILABLE",
        "sha256": None,
        "bytes": 0,
        "content_type": None,
        "last_modified": None,
        "reason": None,
    }
    try:
        parsed = urlparse(spec["url"])
        if parsed.scheme != "https" or parsed.hostname != spec["host"]:
            raise ValueError("Configured source URL is not HTTPS on its allowlisted host")
        if not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
            raise ValueError("Invalid source fetch timeout")
        request = urllib.request.Request(
            spec["url"],
            headers={"Accept": "text/html,application/pdf,text/calendar", "User-Agent": "FRIDAY2-source-audit/1.0"},
        )
        open_url = opener or urllib.request.urlopen
        with open_url(request, timeout=timeout_seconds) as response:
            status = getattr(response, "status", 200)
            final_url = response.geturl()
            final = urlparse(final_url)
            if status != 200:
                raise ValueError("HTTP status is not 200")
            if final.scheme != "https" or final.hostname != spec["host"]:
                raise ValueError("Source redirected outside its allowlisted HTTPS host")
            headers = response.headers
            content_type = headers.get("Content-Type", "")
            if not _safe_content_type(content_type, spec["kind"]):
                raise ValueError("Unexpected source content type")
            body = response.read(MAX_SOURCE_BYTES + 1)
            if len(body) > MAX_SOURCE_BYTES:
                raise ValueError("Source exceeds maximum archive size")
            if not body:
                raise ValueError("Source returned an empty body")
            if spec["kind"] == "pdf" and not body.startswith(b"%PDF-"):
                raise ValueError("PDF signature validation failed")
            if spec["kind"] == "html":
                prefix = body.lstrip()[:256].lower()
                if b"<html" not in prefix and b"<!doctype html" not in prefix:
                    raise ValueError("HTML document signature validation failed")
            if spec["kind"] == "ical" and b"BEGIN:VCALENDAR" not in body[:512].upper():
                raise ValueError("iCalendar signature validation failed")
            row.update({
                "status": "ARCHIVED",
                "sha256": hashlib.sha256(body).hexdigest(),
                "bytes": len(body),
                "content_type": content_type,
                "last_modified": headers.get("Last-Modified"),
                "final_url": final_url,
            })
            return row, body
    except Exception as exc:
        row["reason"] = str(exc)[:300]
        return row, None


def archive_sources(output_dir: str | Path, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                    opener=None, fetched_at: datetime | None = None) -> dict:
    """Save source bytes and manifest. Any missing source keeps overall status partial."""
    now = fetched_at or datetime.now(timezone.utc)
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = Path(output_dir) / stamp
    target.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, spec in SOURCES.items():
        row, body = fetch_source(name, spec, timeout_seconds, opener, now)
        if body is not None:
            suffix = {"pdf": "pdf", "html": "html", "ical": "ics"}[spec["kind"]]
            (target / f"{name}.{suffix}").write_bytes(body)
        rows.append(row)
    archived = sum(row["status"] == "ARCHIVED" for row in rows)
    event_extraction = {"status": "NOT_AVAILABLE", "source_id": "bls_official_ical",
                        "event_count": 0, "reason": "BLS iCalendar source unavailable"}
    bls_row = next((row for row in rows if row["source_id"] == "bls_official_ical"), None)
    if bls_row and bls_row["status"] == "ARCHIVED":
        try:
            from friday2_bls_ical import parse_bls_ical
            events = parse_bls_ical((target / "bls_official_ical.ics").read_bytes())
            payload = {"source_id": "bls_official_ical", "source_url": bls_row["url"],
                       "source_sha256": bls_row["sha256"], "events": events}
            (target / "bls_events.json").write_text(
                json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            event_extraction = {"status": "EXTRACTED_LIMITED_FIELDS",
                                "source_id": "bls_official_ical", "event_count": len(events),
                                "limitations": ["No event-level RRULE/RDATE/EXDATE occurred in this snapshot; future event recurrence fails closed",
                                                "BLS US-Eastern VTIMEZONE transition RRULEs are validated before timezone conversion",
                                                "No impact classification",
                                                "BLS feed is not a complete US economic calendar"]}
        except Exception as exc:
            event_extraction = {"status": "UNAVAILABLE", "source_id": "bls_official_ical",
                                "event_count": 0, "reason": str(exc)[:300]}
    additional_extractions = {}
    if archived:
        from friday2_econ_schedule import parse_bea_schedule, parse_census_schedule
        from friday2_omb_pfei import parse_omb_pfei_pdf
        from friday2_fomc import parse_fomc_calendar
        parser_specs = {
            "bea_schedule_2027": ("bea_events.json", "html", parse_bea_schedule),
            "census_schedule_2027": ("census_events.json", "html", parse_census_schedule),
            "omb_pfei_2027": ("omb_events.json", "pdf", parse_omb_pfei_pdf),
            "fed_fomc_calendar_2027": ("fomc_events.json", "html", parse_fomc_calendar),
        }
        for source_id, (filename, extension, parser) in parser_specs.items():
            source_row = next((row for row in rows if row["source_id"] == source_id), None)
            if not source_row or source_row["status"] != "ARCHIVED":
                additional_extractions[source_id] = {
                    "status": "UNAVAILABLE", "event_count": 0,
                    "reason": "Official source snapshot unavailable"}
                continue
            try:
                source_file = target / (source_id + "." + extension)
                if source_id == "fed_fomc_calendar_2027":
                    revision_row = next(row for row in rows
                                         if row["source_id"] == "fed_fomc_2027_revision")
                    policy_row = next(row for row in rows
                                      if row["source_id"] == "fed_fomc_release_time_policy")
                    if revision_row["status"] != "ARCHIVED" or policy_row["status"] != "ARCHIVED":
                        raise ValueError("Required FOMC schedule/time-policy evidence unavailable")
                    revision_file = target / "fed_fomc_2027_revision.html"
                    policy_file = target / "fed_fomc_release_time_policy.html"
                    events = parser(
                        source_file.read_bytes(), source_row["url"],
                        revision_file.read_bytes(), revision_row["url"],
                        policy_file.read_bytes(), policy_row["url"],
                    )
                else:
                    events = parser(source_file.read_bytes(), source_row["url"])
                payload = {"source_id": source_id, "source_url": source_row["url"],
                           "source_sha256": source_row["sha256"], "events": events}
                (target / filename).write_text(
                    json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                timezone_attested = sum(
                    isinstance(event.get("timezone_attestation"), dict)
                    and event.get("timestamp") is not None for event in events
                )
                timezone_unattested = len(events) - timezone_attested
                if source_id == "census_schedule_2027":
                    source_limitations = [
                        "Timezone attestation applies only to exact official release families; remaining rows retain source-local time"
                    ]
                elif source_id == "fed_fomc_calendar_2027":
                    source_limitations = [
                        "Only regular policy statements/press conferences and the strategy-only meeting are extracted",
                        "FOMC minutes release dates are not generated from the three-week interval",
                        "All 2027 meeting dates remain tentative until confirmed",
                    ]
                else:
                    source_limitations = ["Timezone not established; local time retained"]
                limitations = source_limitations + ["No impact classification", "No trading clearance"]
                additional_extractions[source_id] = {
                    "status": "EXTRACTED_LIMITED_FIELDS", "event_count": len(events),
                    "timezone_attested_event_count": timezone_attested,
                    "timezone_unattested_event_count": timezone_unattested,
                    "limitations": limitations}
            except Exception as exc:
                additional_extractions[source_id] = {
                    "status": "UNAVAILABLE", "event_count": 0, "reason": str(exc)[:300]}
    reconciliation = {"status": "UNAVAILABLE", "source_count": 0, "event_count": 0,
                      "reason": "No successfully extracted source payloads"}
    try:
        from friday2_news_reconcile import reconcile_event_sources
        payload_files = {
            "bls_official_ical": "bls_events.json",
            "bea_schedule_2027": "bea_events.json",
            "census_schedule_2027": "census_events.json",
            "omb_pfei_2027": "omb_events.json",
            "fed_fomc_calendar_2027": "fomc_events.json",
        }
        payloads = {}
        for source_id, filename in payload_files.items():
            path = target / filename
            if path.exists():
                payloads[source_id] = json.loads(path.read_text(encoding="utf-8"))
        if payloads:
            reconciled = reconcile_event_sources(payloads)
            (target / "news_event_reconciliation.json").write_text(
                json.dumps(reconciled, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            reconciliation = {
                "status": "RECONCILED_AVAILABLE_SOURCES" if len(payloads) == 5 else "PARTIAL_SOURCES",
                "source_count": reconciled["source_count"],
                "event_count": reconciled["event_count"],
                "possible_cross_source_match_groups": len(reconciled["possible_cross_source_matches"]),
                "limitations": ["Possible matches are flagged, not merged",
                                "No universal timezone normalization; only source-attested event families receive UTC timestamps", "No impact classification",
                                "No trading clearance"],
            }
    except Exception as exc:
        reconciliation = {"status": "UNAVAILABLE", "source_count": 0,
                          "event_count": 0, "reason": str(exc)[:300]}
    manifest = {
        "schema_version": 4,
        "fetched_at": now.astimezone(timezone.utc).isoformat(),
        "status": "COMPLETE_SNAPSHOT" if archived == len(rows) else "PARTIAL_UNAVAILABLE",
        "source_count": len(rows),
        "archived_count": archived,
        "sources": rows,
        "trading_clearance": "NEVER_GRANTED_BY_THIS_ARCHIVE",
        "event_extraction": event_extraction,
        "additional_event_extractions": additional_extractions,
        "event_reconciliation": reconciliation,
        "coverage_claim": "NO_COMPLETENESS_CLAIM",
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="official_news_archive")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS)
    args = parser.parse_args()
    manifest = archive_sources(args.output_dir, args.timeout)
    print(json.dumps(manifest, indent=2))
    return 0 if manifest["status"] == "COMPLETE_SNAPSHOT" else 2


if __name__ == "__main__":
    raise SystemExit(main())
