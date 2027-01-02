"""A.U.R.A. tamper-evident research ledger primitives.

This module builds and verifies immutable-style hash-chained records in memory.
It does not write files, persist records, connect to a broker, or issue signals.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Mapping, Sequence


GENESIS_HASH = "0" * 64
MAX_LEDGER_RECORDS = 100_000
MAX_SNAPSHOT_BYTES = 256 * 1024
ALLOWED_STATES = {"UNAVAILABLE", "NO_TRADE", "CONFLICT", "RESEARCH_CANDIDATE"}
_ENTRY_FIELDS = {
    "sequence", "event_id", "occurred_at", "instrument", "state",
    "snapshot", "previous_hash", "record_hash",
}


def _canonical_payload(entry: Mapping) -> str:
    payload = {key: entry[key] for key in (
        "sequence", "event_id", "occurred_at", "instrument", "state",
        "snapshot", "previous_hash")}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def _valid_timestamp(value: object) -> bool:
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


def canonical_event_id(instrument: str, occurred_at: str) -> str:
    """Build a stable event identity for equivalent timezone-aware instants."""
    if not isinstance(instrument, str) or not instrument.strip():
        raise ValueError("instrument must be non-empty")
    if not _valid_timestamp(occurred_at):
        raise ValueError("occurred_at must be timezone-aware ISO-8601")
    parsed = datetime.fromisoformat(occurred_at.replace("Z", "+00:00"))
    # UTC is explicit so identity is independent of the machine's local timezone.
    instant = parsed.astimezone(timezone.utc)
    return f"{instrument.strip()}:{instant.isoformat()}"


def build_ledger_entry(*, sequence: int, event_id: str, occurred_at: str,
                       instrument: str, state: str, snapshot: Mapping,
                       previous_hash: str = GENESIS_HASH) -> dict:
    """Create one deterministic hash-chained research record."""
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
        raise ValueError("sequence must be a positive integer")
    if not isinstance(event_id, str) or not event_id.strip():
        raise ValueError("event_id must be non-empty")
    if not _valid_timestamp(occurred_at):
        raise ValueError("occurred_at must be timezone-aware ISO-8601")
    if not isinstance(instrument, str) or not instrument.strip():
        raise ValueError("instrument must be non-empty")
    if not isinstance(state, str) or state not in ALLOWED_STATES:
        raise ValueError("state is not an allowed research-ledger state")
    if not isinstance(snapshot, Mapping):
        raise ValueError("snapshot must be a mapping")
    if not isinstance(previous_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", previous_hash):
        raise ValueError("previous_hash must be a 64-character lowercase SHA-256 hex digest")
    try:
        safe_snapshot = json.loads(json.dumps(snapshot, sort_keys=True,
                                              ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("snapshot must contain finite JSON-compatible values") from exc
    snapshot_size = len(json.dumps(safe_snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8"))
    if snapshot_size > MAX_SNAPSHOT_BYTES:
        raise ValueError(f"snapshot exceeds the {MAX_SNAPSHOT_BYTES}-byte safety limit")
    entry = {
        "sequence": sequence, "event_id": event_id, "occurred_at": occurred_at,
        "instrument": instrument, "state": state, "snapshot": safe_snapshot,
        "previous_hash": previous_hash,
    }
    entry["record_hash"] = hashlib.sha256(_canonical_payload(entry).encode("utf-8")).hexdigest()
    return entry


def verify_ledger(entries: Sequence[Mapping]) -> tuple[bool, tuple[str, ...]]:
    """Verify schema, order, unique IDs, chain links and record digests."""
    if not isinstance(entries, (list, tuple)):
        return False, ("Ledger must be a list or tuple.",)
    if len(entries) > MAX_LEDGER_RECORDS:
        return False, (f"Ledger exceeds the {MAX_LEDGER_RECORDS}-record safety limit.",)
    issues = []
    previous_hash = GENESIS_HASH
    seen_ids = set()
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, Mapping) or set(entry) != _ENTRY_FIELDS:
            issues.append(f"Entry {index}: malformed schema.")
            break
        if (not isinstance(entry.get("sequence"), int)
                or isinstance(entry.get("sequence"), bool) or entry.get("sequence") != index):
            issues.append(f"Entry {index}: sequence is not contiguous.")
        event_id = entry.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip() or event_id in seen_ids:
            issues.append(f"Entry {index}: event_id is missing or duplicated.")
        else:
            seen_ids.add(event_id)
        if not _valid_timestamp(entry.get("occurred_at")):
            issues.append(f"Entry {index}: timestamp is invalid.")
        if not isinstance(entry.get("instrument"), str) or not entry["instrument"].strip():
            issues.append(f"Entry {index}: instrument is invalid.")
        if not isinstance(entry.get("state"), str) or entry.get("state") not in ALLOWED_STATES:
            issues.append(f"Entry {index}: state is not permitted.")
        if not isinstance(entry.get("snapshot"), Mapping):
            issues.append(f"Entry {index}: snapshot is invalid.")
        if entry.get("previous_hash") != previous_hash:
            issues.append(f"Entry {index}: previous hash does not match the chain.")
        try:
            digest = hashlib.sha256(_canonical_payload(entry).encode("utf-8")).hexdigest()
        except (KeyError, TypeError, ValueError, OverflowError):
            issues.append(f"Entry {index}: payload cannot be canonicalised.")
            break
        if entry.get("record_hash") != digest:
            issues.append(f"Entry {index}: record hash mismatch.")
        previous_hash = entry.get("record_hash") if isinstance(entry.get("record_hash"), str) else ""
    return not issues, tuple(issues)
