"""Append-only research audit ledger for complete scanner decisions.

Each invocation writes one self-contained JSONL record, including blocked
candidates and NO_TRADE reasons. The ledger is durable only when the workflow
commits the daily file back to the development branch.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
PLAN_KEYS = ("plan_a_analysis", "plan_b_analysis", "plan_c_analysis")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _scan_id(result: dict[str, Any], metadata: dict[str, Any]) -> str:
    run_id = metadata.get("github_run_id")
    attempt = metadata.get("github_run_attempt")
    if run_id:
        return f"github:{run_id}:{attempt or '1'}"
    timestamp = result.get("scan_time") or result.get("timestamp")
    if isinstance(timestamp, str) and timestamp:
        return "local:" + hashlib.sha256(timestamp.encode("utf-8")).hexdigest()[:24]
    return "local:" + hashlib.sha256(
        json.dumps(result, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:24]


def _candidate_snapshot(name: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {"source": name, "status": "UNAVAILABLE", "details": value}
    return {
        "source": name,
        "status": value.get("status", "UNAVAILABLE"),
        "signal_id": value.get("signal_id"),
        "direction": value.get("direction") or (
            value.get("signal", {}).get("direction")
            if isinstance(value.get("signal"), dict) else None
        ),
        "reason": value.get("reason"),
        "plan": value.get("plan"),
        "signal": value.get("signal"),
        "details": value,
    }


def build_scan_record(
    result: dict[str, Any],
    metadata: dict[str, Any] | None = None,
    recorded_at: datetime | None = None,
) -> dict[str, Any]:
    """Build a fully self-contained research record without dropping diagnostics."""
    if not isinstance(result, dict):
        raise ValueError("scan result must be an object")
    metadata = dict(metadata or {})
    recorded_at = recorded_at or _utc_now()
    if recorded_at.tzinfo is None or recorded_at.utcoffset() is None:
        raise ValueError("recorded_at must be timezone-aware")
    candidates = [_candidate_snapshot("baseline", result)]
    for key in PLAN_KEYS:
        candidates.append(_candidate_snapshot(key, result.get(key)))
    status = result.get("status", "UNAVAILABLE")
    global_risk = result.get("global_risk")
    gates = {
        "global_risk": global_risk if isinstance(global_risk, dict) else {
            "status": "UNAVAILABLE", "allow_new_entries": False,
            "reason": "Global risk assessment missing",
        },
        "news": result.get("economic_news", {"status": "UNAVAILABLE"}),
        "session": {
            "status": (
                global_risk.get("session_status", "UNAVAILABLE")
                if isinstance(global_risk, dict) else "UNAVAILABLE"
            )
        },
    }
    # The user-approved forward-test phase is research-only until both gates
    # have been independently attested. No scanner result is actionable here.
    return {
        "schema_version": SCHEMA_VERSION,
        "record_type": "friday2_scan",
        "scan_id": _scan_id(result, metadata),
        "recorded_at": recorded_at.astimezone(timezone.utc).isoformat(),
        "classification": "RESEARCH_ONLY",
        "actionable": False,
        "decision_status": status,
        "decision_reason": result.get("reason"),
        "candidates": candidates,
        "gates": gates,
        "metadata": {
            "github_run_id": metadata.get("github_run_id"),
            "github_run_attempt": metadata.get("github_run_attempt"),
            "github_ref": metadata.get("github_ref"),
            "github_sha": metadata.get("github_sha"),
            "source": metadata.get("source", "friday2_preview"),
        },
        # Preserve every strategy, arbitration, data-quality and risk diagnostic.
        "scan": result,
    }


def _record_digest(record: dict[str, Any]) -> str:
    """Hash canonical record content, excluding the digest field itself."""
    payload = {key: value for key, value in record.items() if key != "record_hash"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def append_scan_record(
    path: str | os.PathLike[str],
    result: dict[str, Any],
    metadata: dict[str, Any] | None = None,
    recorded_at: datetime | None = None,
) -> dict[str, Any]:
    """Append one JSONL record, fsync it, and reject corrupt existing ledgers."""
    target = Path(path)
    record = build_scan_record(result, metadata, recorded_at)
    target.parent.mkdir(parents=True, exist_ok=True)
    previous_hash = None
    if target.exists():
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            raise ValueError("Research ledger cannot be read; refusing to overwrite") from exc
        previous_hash = None
        for line in lines:
            if not line.strip():
                raise ValueError("Research ledger contains an empty JSONL record")
            try:
                previous = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Research ledger contains a corrupt JSONL record") from exc
            if not isinstance(previous, dict) or previous.get("schema_version") != SCHEMA_VERSION:
                raise ValueError("Research ledger contains an unsupported record")
            stored_hash = previous.get("record_hash")
            if stored_hash is not None:
                if (not isinstance(stored_hash, str)
                        or stored_hash != _record_digest(previous)
                        or ("previous_record_hash" in previous
                            and previous.get("previous_record_hash") != previous_hash)):
                    raise ValueError("Research ledger record integrity check failed")
                previous_hash = stored_hash
            if previous.get("scan_id") == record["scan_id"]:
                return {"status": "DUPLICATE", "scan_id": record["scan_id"],
                        "path": str(target)}
    record["previous_record_hash"] = previous_hash
    record["record_hash"] = _record_digest(record)
    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with target.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(encoded + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return {"status": "APPENDED", "scan_id": record["scan_id"],
            "path": str(target), "sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest()}


def default_ledger_path(now: datetime | None = None) -> Path:
    now = now or _utc_now()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    day = now.astimezone(timezone.utc).date().isoformat()
    root = os.environ.get("FRIDAY2_LEDGER_DIR", ".friday2-ledger")
    return Path(root) / f"{day}.jsonl"
