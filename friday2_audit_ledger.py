"""Append-only research audit ledger for complete scanner decisions.

Each invocation writes one self-contained JSONL record, including blocked
candidates and NO_TRADE reasons. The ledger is durable only when the workflow
commits the daily file back to the development branch.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import datetime, timedelta, timezone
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


def _missed_move_audit(previous_record: dict[str, Any] | None,
                        current_result: dict[str, Any]) -> dict[str, Any]:
    """Compare consecutive scan snapshots only when the full M5 window exists."""
    if previous_record is None:
        return {"status": "BASELINE_NO_PRIOR_SCAN", "root_cause": "NOT_APPLICABLE"}
    previous_scan = previous_record.get("scan", {})
    previous_jaal = previous_scan.get("jaal_control_analysis", {})
    previous_map = previous_jaal.get("jaal_map", {})
    current_jaal = current_result.get("jaal_control_analysis", {})
    current_map = current_jaal.get("jaal_map", {})
    anchor = previous_map.get("last_closed_m5")
    recent = current_map.get("recent_m5_window", [])
    previous_time = previous_scan.get("scan_time")
    current_time = current_result.get("scan_time")
    if not isinstance(anchor, dict) or not isinstance(recent, list):
        return {"status": "UNAVAILABLE", "root_cause": "MISSING_MARKET_SNAPSHOT"}
    try:
        start = datetime.fromisoformat(str(previous_time).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(current_time).replace("Z", "+00:00"))
        anchor_stamp = datetime.fromisoformat(str(anchor["time"]).replace("Z", "+00:00"))
        if (start.tzinfo is None or end.tzinfo is None or anchor_stamp.tzinfo is None
                or start.utcoffset() is None or end.utcoffset() is None
                or anchor_stamp.utcoffset() is None or end <= start
                or anchor_stamp + timedelta(minutes=5) > start):
            raise ValueError
        anchor_price = float(anchor["close"])
        if not math.isfinite(anchor_price) or anchor_price <= 0:
            raise ValueError
        # Build the exact set of M5 opens whose candle closes inside
        # (previous_scan, current_scan]. A short rolling snapshot must never
        # be presented as a complete missed-move audit.
        first_open = int(start.timestamp() // 300) * 300
        last_open = int((end.timestamp() - 300) // 300) * 300
        expected_count = ((last_open - first_open) // 300 + 1
                          if last_open >= first_open else 0)
        # The Jaal snapshot intentionally carries at most four M5 candles.
        # Reject longer intervals before allocating or pretending to audit them.
        if expected_count < 1 or expected_count > min(len(recent), 4):
            raise ValueError
        expected = range(first_open, last_open + 1, 300)
        observed = []
        for row in recent:
            if not isinstance(row, dict):
                raise ValueError
            stamp = datetime.fromisoformat(str(row["time"]).replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError
            stamp = stamp.astimezone(timezone.utc)
            values = [float(row[key]) for key in ("high", "low", "close")]
            if (any(not math.isfinite(value) for value in values)
                    or values[0] <= 0 or values[1] <= 0
                    or values[0] < values[1]
                    or not values[1] <= values[2] <= values[0]):
                raise ValueError
            candle_close = stamp + timedelta(minutes=5)
            if start < candle_close <= end:
                observed.append((int(stamp.timestamp()), values[0], values[1]))
        observed_opens = [item[0] for item in observed]
        if (len(observed_opens) != expected_count
                or any(actual != wanted for actual, wanted in zip(observed_opens, expected))
                or len(set(observed_opens)) != len(observed_opens)):
            raise ValueError
        highs = [item[1] for item in observed]
        lows = [item[2] for item in observed]
    except (KeyError, TypeError, ValueError, OverflowError):
        return {
            "status": "UNAVAILABLE",
            "root_cause": "SCAN_GAP_OR_INSUFFICIENT_CANDLE_WINDOW",
            "captured_points": None,
        }

    prior_eval = previous_jaal.get("entry_evaluation", {})
    prior_candidates = prior_eval.get("candidates", []) if isinstance(prior_eval, dict) else []
    prior_candidates = prior_candidates if isinstance(prior_candidates, list) else []
    prior_gate = previous_record.get("gates", {}).get("global_risk", {})
    gate_blocked = (
        bool(prior_candidates) and isinstance(prior_gate, dict)
        and prior_gate.get("allow_new_entries") is False
    )
    if gate_blocked:
        root_cause = "GATE"
        explanation = "A Jaal research candidate existed, but the recorded global gate did not authorize entries."
    elif prior_candidates:
        root_cause = "FILL_NOT_TRACKED"
        explanation = "A Jaal candidate existed; no order/fill integration exists, so captured movement cannot be claimed."
    else:
        root_cause = "FILTER_LOCATION_DELAY_UNRESOLVED"
        explanation = "No Jaal candidate existed at the prior scan; current snapshots cannot distinguish filter, location or timing."
    max_high, min_low = max(highs), min(lows)
    return {
        "status": "AUDITED_MARKET_WINDOW",
        "from_scan_id": previous_record.get("scan_id"),
        "from_scan_time": previous_time,
        "to_scan_time": current_time,
        "anchor_close": round(anchor_price, 2),
        "market_upside_points": round(max(0.0, max_high - anchor_price), 2),
        "market_downside_points": round(max(0.0, anchor_price - min_low), 2),
        "market_range_points": round(max_high - min_low, 2),
        "observed_m5_candles": len(observed),
        "expected_m5_candles": expected_count,
        "prior_jaal_candidate_count": len(prior_candidates),
        "captured_points": None,
        "execution_fill_tracking": False,
        "root_cause": root_cause,
        "explanation": explanation,
        "other_causes": ["FILTER", "LOCATION", "DELAY"] if not prior_candidates else [],
        "classification": "RESEARCH_ONLY",
        "actionable": False,
    }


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
    latest_previous = None
    seen_hashed_record = False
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
            if stored_hash is None:
                if seen_hashed_record:
                    raise ValueError("Research ledger record integrity check failed: unhashed record after hash chain began")
            else:
                if (not isinstance(stored_hash, str)
                        or stored_hash != _record_digest(previous)
                        or "previous_record_hash" not in previous
                        or previous.get("previous_record_hash") != previous_hash):
                    raise ValueError("Research ledger record integrity check failed")
                seen_hashed_record = True
                previous_hash = stored_hash
            latest_previous = previous
            if previous.get("scan_id") == record["scan_id"]:
                return {"status": "DUPLICATE", "scan_id": record["scan_id"],
                        "path": str(target)}
    record["missed_move_audit"] = _missed_move_audit(latest_previous, result)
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
