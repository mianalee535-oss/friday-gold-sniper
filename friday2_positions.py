"""Persistent, alert-only position journal for F.R.I.D.A.Y. 2.0.

Single-writer JSON store. It records monitoring events and prevents the same
position event from being emitted twice after process restarts. It never places,
modifies, or closes broker orders.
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
MAX_POSITIONS = 500
MAX_EVENTS_PER_POSITION = 20
_POSITION_ID = re.compile(r"^[0-9a-f]{16,64}$")
_DIRECTIONS = {"BUY", "SELL"}
_TERMINAL = {"STOP_TOUCHED", "TP2_TOUCHED"}


def _utc(value: Optional[datetime] = None) -> str:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat()


def empty_state() -> dict:
    return {"schema_version": SCHEMA_VERSION, "positions": []}


def _validate(state: dict) -> dict:
    if not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported or invalid position journal schema")
    positions = state.get("positions")
    if not isinstance(positions, list) or len(positions) > MAX_POSITIONS:
        raise ValueError("Invalid position list")
    ids = set()
    normalized = []
    for item in positions:
        if not isinstance(item, dict):
            raise ValueError("Invalid position entry")
        pid = item.get("position_id")
        if not isinstance(pid, str) or not _POSITION_ID.fullmatch(pid) or pid in ids:
            raise ValueError("Invalid or duplicate position ID")
        ids.add(pid)
        if item.get("direction") not in _DIRECTIONS:
            raise ValueError("Invalid position direction")
        levels = [item.get(k) for k in ("entry", "stop", "target1", "target2")]
        if any(isinstance(x, bool) or not isinstance(x, (int, float))
               or not (float("-inf") < float(x) < float("inf")) or x <= 0
               for x in levels):
            raise ValueError("Invalid position levels")
        direction = item["direction"]
        entry, stop, tp1, tp2 = levels
        ordered = stop < entry < tp1 < tp2 if direction == "BUY" else tp2 < tp1 < entry < stop
        if not ordered:
            raise ValueError("Position levels are not correctly ordered")
        status = item.get("status")
        if status not in {"OPEN", "TP1_PARTIAL_ALERT", "REVERSAL_WARNING",
                          "STOP_TOUCHED", "TP2_TOUCHED"}:
            raise ValueError("Invalid position status")
        if not isinstance(item.get("partial_taken"), bool):
            raise ValueError("Invalid partial_taken flag")
        created = item.get("created_at")
        try:
            parsed = datetime.fromisoformat(created.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("Invalid position creation timestamp") from exc
        events = item.get("events")
        if not isinstance(events, list) or len(events) > MAX_EVENTS_PER_POSITION:
            raise ValueError("Invalid position event history")
        event_ids = set()
        clean_events = []
        for event in events:
            if not isinstance(event, dict):
                raise ValueError("Invalid position event")
            event_id, event_type, event_time = (event.get("event_id"),
                                                event.get("event_type"),
                                                event.get("event_time"))
            if (not isinstance(event_id, str) or not re.fullmatch(r"[0-9a-f]{16}", event_id)
                    or event_id in event_ids):
                raise ValueError("Invalid or duplicate event ID")
            if event_type not in {"TP1_PARTIAL_ALERT", "REVERSAL_WARNING",
                                  "STOP_TOUCHED", "TP2_TOUCHED"}:
                raise ValueError("Invalid event type")
            try:
                stamp = datetime.fromisoformat(event_time.replace("Z", "+00:00"))
                if stamp.tzinfo is None or stamp.utcoffset() is None:
                    raise ValueError
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError("Invalid event timestamp") from exc
            event_ids.add(event_id)
            clean_events.append({"event_id": event_id, "event_type": event_type,
                                 "event_time": stamp.astimezone(timezone.utc).isoformat()})
        last_checked = item.get("last_checked")
        if last_checked is not None:
            try:
                checked = datetime.fromisoformat(last_checked.replace("Z", "+00:00"))
                if checked.tzinfo is None or checked.utcoffset() is None:
                    raise ValueError
                last_checked = checked.astimezone(timezone.utc).isoformat()
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError("Invalid position last_checked timestamp") from exc
        normalized.append({
            "position_id": pid, "direction": direction,
            "entry": float(entry), "stop": float(stop),
            "target1": float(tp1), "target2": float(tp2),
            "status": status, "partial_taken": item["partial_taken"],
            "created_at": parsed.astimezone(timezone.utc).isoformat(),
            "last_checked": last_checked,
            "events": clean_events,
        })
    return {"schema_version": SCHEMA_VERSION, "positions": normalized}


def load_positions(path: str | os.PathLike) -> dict:
    target = Path(path)
    if not target.exists():
        return empty_state()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Position journal unreadable; refusing to reset history") from exc
    return _validate(raw)


def save_positions(path: str | os.PathLike, state: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    valid = _validate(state)
    payload = json.dumps(valid, indent=2, sort_keys=True) + "\n"
    handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
        dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp", delete=False)
    temp_name = handle.name
    try:
        with handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _validate(json.loads(Path(temp_name).read_text(encoding="utf-8")))
        os.replace(temp_name, target)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def register_position(path: str | os.PathLike, position_id: str, direction: str,
                      entry: float, stop: float, target1: float, target2: float,
                      now: Optional[datetime] = None) -> dict:
    if not isinstance(position_id, str) or not _POSITION_ID.fullmatch(position_id):
        raise ValueError("position_id must be 16-64 lowercase hexadecimal characters")
    candidate = {"position_id": position_id, "direction": direction, "entry": entry,
        "stop": stop, "target1": target1, "target2": target2, "status": "OPEN",
        "partial_taken": False, "created_at": _utc(now), "last_checked": None, "events": []}
    # Validate all inputs before touching the persisted state.
    _validate({"schema_version": SCHEMA_VERSION, "positions": [candidate]})
    state = load_positions(path)
    existing = next((p for p in state["positions"] if p["position_id"] == position_id), None)
    if existing:
        if any(existing[k] != candidate[k] for k in
               ("direction", "entry", "stop", "target1", "target2")):
            raise ValueError("position_id already exists with different levels")
        return {"status": "DUPLICATE", "position": existing}
    if len(state["positions"]) >= MAX_POSITIONS:
        raise ValueError("Position journal capacity reached")
    state["positions"].append(candidate)
    save_positions(path, state)
    return {"status": "REGISTERED", "position": candidate}


def record_monitoring(path: str | os.PathLike, position_id: str, monitoring: dict,
                      now: Optional[datetime] = None) -> dict:
    if not isinstance(monitoring, dict):
        raise ValueError("monitoring result must be an object")
    allowed = {"MONITOR", "TP1_PARTIAL_ALERT", "REVERSAL_WARNING",
               "STOP_TOUCHED", "TP2_TOUCHED"}
    status = monitoring.get("status")
    if status not in allowed:
        raise ValueError("Unsupported monitoring status")
    stamp = _utc(now)
    state = load_positions(path)
    position = next((p for p in state["positions"] if p["position_id"] == position_id), None)
    if position is None:
        raise KeyError("Position not found")
    if position["status"] in _TERMINAL:
        return {"status": "TERMINAL", "position": position, "new_events": []}
    # Terminal events take precedence over non-terminal warnings.
    event_types = []
    # Preserve a TP1 event even when a later candle in this same batch reaches
    # SL/TP2. The core reports the exact TP1 candle separately.
    if (monitoring.get("partial_profit") or status == "TP1_PARTIAL_ALERT") and not position["partial_taken"]:
        event_types.append("TP1_PARTIAL_ALERT")
    if monitoring.get("stop_touched") or status == "STOP_TOUCHED":
        event_types.append("STOP_TOUCHED")
    elif monitoring.get("tp2_touched") or status == "TP2_TOUCHED":
        event_types.append("TP2_TOUCHED")
    elif monitoring.get("reversal_risk") or status == "REVERSAL_WARNING":
        event_types.append("REVERSAL_WARNING")
    created = []
    known = {e["event_id"] for e in position["events"]}
    for event_type in event_types:
        if event_type == "TP1_PARTIAL_ALERT":
            event_candle = monitoring.get("tp1_event_candle") or monitoring.get("event_candle")
        elif event_type == "REVERSAL_WARNING":
            event_candle = monitoring.get("last_closed_candle")
        else:
            event_candle = monitoring.get("event_candle") or monitoring.get("last_closed_candle")
        seed = f"{position_id}|{event_type}|{event_candle or stamp}"
        import hashlib
        event_id = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]
        if event_id in known:
            continue
        if len(position["events"]) >= MAX_EVENTS_PER_POSITION:
            raise ValueError("Position event history capacity reached")
        event = {"event_id": event_id, "event_type": event_type, "event_time": stamp}
        position["events"].append(event)
        known.add(event_id)
        created.append(event)
    if any(e["event_type"] == "TP1_PARTIAL_ALERT" for e in created):
        position["partial_taken"] = True
    if any(e["event_type"] == "STOP_TOUCHED" for e in created):
        position["status"] = "STOP_TOUCHED"
    elif any(e["event_type"] == "TP2_TOUCHED" for e in created):
        position["status"] = "TP2_TOUCHED"
    elif any(e["event_type"] == "TP1_PARTIAL_ALERT" for e in created):
        position["status"] = "TP1_PARTIAL_ALERT"
    elif any(e["event_type"] == "REVERSAL_WARNING" for e in created):
        position["status"] = "REVERSAL_WARNING"
    position["last_checked"] = monitoring.get("last_closed_candle") or stamp
    save_positions(path, state)
    return {"status": "UPDATED" if created else "NO_NEW_EVENT",
            "position": position, "new_events": created}
