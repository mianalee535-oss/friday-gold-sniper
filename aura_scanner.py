"""Bounded, caller-driven batch scanner for AURA research cycles.

This module evaluates supplied snapshots only. It does not schedule itself,
fetch feeds, poll markets, or emit actionable signals.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from collections.abc import Mapping
from typing import Any, Iterable

from aura_ledger import canonical_event_id
from aura_ledger_store import load_ledger_file
from aura_pipeline import AURAPipelineReport, evaluate_research_cycle


@dataclass(frozen=True)
class AURAScanItem:
    instrument: str | None
    occurred_at: str | None
    state: str
    report: AURAPipelineReport | None
    issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class AURABatchScanReport:
    state: str
    items: tuple[AURAScanItem, ...]
    processed: int
    rejected: int
    ledger_state: str
    reasons: tuple[str, ...]
    research_only: bool = True
    actionable: bool = False


_REQUIRED = {
    "findings", "market_data_report", "session_report", "news_report",
    "instrument", "occurred_at", "detector_versions", "market_snapshot",
}


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return False
        # Canonical UTC conversion can overflow for extreme offset/year pairs.
        parsed.astimezone(timezone.utc)
        return True
    except (ValueError, OverflowError):
        return False


def scan_research_batch(cycles: Iterable[Mapping], *, ledger_path=None,
                        execution_state: str = "UNAVAILABLE",
                        min_independent_families: int = 2,
                        max_cycles: int = 1000) -> AURABatchScanReport:
    """Evaluate a finite set of caller-supplied snapshots in input order."""
    if (not isinstance(cycles, (list, tuple)) or isinstance(max_cycles, bool)
            or not isinstance(max_cycles, int) or not 1 <= max_cycles <= 10000
            or len(cycles) > max_cycles):
        return AURABatchScanReport(
            "UNAVAILABLE", (), 0, 0, "NOT_ATTEMPTED",
            ("Cycles must be a bounded list or tuple within max_cycles.",))
    if (isinstance(min_independent_families, bool)
            or not isinstance(min_independent_families, int)
            or min_independent_families < 2):
        return AURABatchScanReport(
            "UNAVAILABLE", (), 0, len(cycles), "NOT_ATTEMPTED",
            ("Independent-family threshold is invalid.",))

    existing_ids = set()
    if ledger_path is not None:
        existing = load_ledger_file(ledger_path)
        if existing.state != "VERIFIED":
            return AURABatchScanReport(
                "UNAVAILABLE", (), 0, len(cycles), "UNAVAILABLE",
                ("Existing research ledger failed integrity checks; batch refused.",
                 *existing.issues))
        existing_ids = {canonical_event_id(entry["instrument"], entry["occurred_at"])
                        for entry in existing.entries}

    seen_ids = set()
    items = []
    processed = rejected = 0
    for index, cycle in enumerate(cycles):
        if not isinstance(cycle, Mapping) or not _REQUIRED.issubset(cycle):
            items.append(AURAScanItem(None, None, "UNAVAILABLE", None,
                                      (f"Cycle {index + 1} is missing required fields.",)))
            rejected += 1
            continue
        instrument = cycle.get("instrument")
        occurred_at = cycle.get("occurred_at")
        if (not isinstance(instrument, str) or not instrument.strip()
                or not _valid_timestamp(occurred_at)
                or not isinstance(cycle.get("detector_versions"), Mapping)
                or not isinstance(cycle.get("market_snapshot"), Mapping)):
            items.append(AURAScanItem(
                instrument if isinstance(instrument, str) else None,
                occurred_at if isinstance(occurred_at, str) else None,
                "UNAVAILABLE", None,
                ("Cycle identity, timestamp, or provenance metadata is invalid.",)))
            rejected += 1
            continue

        event_id = canonical_event_id(instrument, occurred_at)
        if event_id in seen_ids or event_id in existing_ids:
            items.append(AURAScanItem(
                instrument, occurred_at, "UNAVAILABLE", None,
                ("Duplicate cycle identity; replay was refused.",)))
            rejected += 1
            continue
        seen_ids.add(event_id)

        try:
            report = evaluate_research_cycle(
                findings=cycle["findings"],
                market_data_report=cycle["market_data_report"],
                session_report=cycle["session_report"],
                news_report=cycle["news_report"],
                instrument=instrument, occurred_at=occurred_at,
                detector_versions=cycle["detector_versions"],
                market_snapshot=cycle["market_snapshot"],
                ledger_path=ledger_path, execution_state=execution_state,
                min_independent_families=min_independent_families)
        except Exception:
            # Do not leak exception details or allow one bad cycle to terminate
            # the batch. The failed item is explicitly unavailable.
            items.append(AURAScanItem(
                instrument, occurred_at, "UNAVAILABLE", None,
                ("Cycle evaluation failed safely; inspect local diagnostics.",)))
            rejected += 1
            continue
        items.append(AURAScanItem(
            instrument, occurred_at, report.verdict.state, report))
        processed += 1

    ledger_write_failed = (
        ledger_path is not None
        and any(report.ledger_state != "VERIFIED" for report in ledger_reports)
    )
    if rejected or ledger_write_failed:
        state = "PARTIAL" if processed else "UNAVAILABLE"
    else:
        state = "VERIFIED"
    ledger_reports = [item.report for item in items if item.report is not None]
    if ledger_path is None:
        ledger_state = "NOT_CONFIGURED"
    elif not ledger_reports or any(report.ledger_state != "VERIFIED" for report in ledger_reports):
        ledger_state = "UNAVAILABLE"
    elif any(not report.ledger_durable for report in ledger_reports):
        ledger_state = "DURABILITY_DEGRADED"
    else:
        ledger_state = "VERIFIED"
    if ledger_path is not None and processed == 0:
        ledger_state = "NOT_WRITTEN"
    reasons = (
        "Finite caller-supplied batch only; no continuous scheduler or live feed is active.",
        "Every result remains research-only and non-actionable.",
    )
    return AURABatchScanReport(
        state, tuple(items), processed, rejected, ledger_state, reasons)
