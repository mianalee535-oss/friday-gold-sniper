"""Small, dependency-free persistent signal deduplication store.

This module is deliberately not wired into the live workflow yet. It provides
an atomic single-writer JSON store for a future reviewed integration.
Concurrent writers must share an external lock; atomic replace alone does not
prevent lost updates from simultaneous read/modify/write operations.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

SCHEMA_VERSION = 1
MAX_SIGNAL_IDS = 500
_SIGNAL_ID = re.compile(r"^[0-9a-f]{16}$")


def _timestamp(value: Optional[datetime] = None) -> str:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat()


def empty_state() -> dict:
    return {"schema_version": SCHEMA_VERSION, "seen_signals": []}


def load_state(path: str | os.PathLike) -> dict:
    """Load validated state; missing files are new state, corrupt files fail closed."""
    target = Path(path)
    if not target.exists():
        return empty_state()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Signal state is unreadable; refusing to reset deduplication history") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported or invalid signal state schema")
    entries = data.get("seen_signals")
    if not isinstance(entries, list) or len(entries) > MAX_SIGNAL_IDS:
        raise ValueError("Invalid signal history")
    seen = set()
    normalized = []
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("Invalid signal history entry")
        signal_id, recorded_at = item.get("signal_id"), item.get("recorded_at")
        if not isinstance(signal_id, str) or not _SIGNAL_ID.fullmatch(signal_id):
            raise ValueError("Invalid signal ID in persistent history")
        if signal_id in seen or not isinstance(recorded_at, str):
            raise ValueError("Duplicate ID or invalid timestamp in persistent history")
        try:
            parsed = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError
        except ValueError as exc:
            raise ValueError("Invalid timestamp in persistent history") from exc
        seen.add(signal_id)
        normalized.append({"signal_id": signal_id, "recorded_at": parsed.astimezone(timezone.utc).isoformat()})
    return {"schema_version": SCHEMA_VERSION, "seen_signals": normalized}


def save_state(path: str | os.PathLike, state: dict) -> None:
    """Validate and atomically replace the JSON state file in its own directory."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Reuse the same strict schema validation before persisting.
    payload = json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=str(target.parent),
        prefix=f".{target.name}.", suffix=".tmp", delete=False,
    ) as handle:
        temp_name = handle.name
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
    try:
        # Validate the bytes written before replacing the prior good state.
        load_state(temp_name)
        os.replace(temp_name, target)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def record_signal(path: str | os.PathLike, signal_id: str,
                  now: Optional[datetime] = None) -> dict:
    """Persist a new deterministic ID, or report DUPLICATE without rewriting."""
    if not isinstance(signal_id, str) or not _SIGNAL_ID.fullmatch(signal_id):
        raise ValueError("signal_id must be a 16-character lowercase hexadecimal ID")
    recorded_at = _timestamp(now)
    state = load_state(path)
    existing = {item["signal_id"] for item in state["seen_signals"]}
    if signal_id in existing:
        return {"status": "DUPLICATE", "signal_id": signal_id,
                "stored_count": len(state["seen_signals"])}
    state["seen_signals"].append({"signal_id": signal_id, "recorded_at": recorded_at})
    state["seen_signals"] = state["seen_signals"][-MAX_SIGNAL_IDS:]
    save_state(path, state)
    return {"status": "RECORDED", "signal_id": signal_id,
            "stored_count": len(state["seen_signals"])}
