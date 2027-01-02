"""Alert-only bridge from closed M5 candles to the persistent position journal.

This module does not discover broker fills or place/modify/close orders.
Callers must register only positions confirmed by their own trusted source.
"""
from __future__ import annotations

from datetime import datetime
from os import PathLike
from typing import Optional

from friday2_core import monitor_position, parse_closed_candles
from friday2_positions import load_positions, record_monitoring


def monitor_open_positions(path: str | PathLike, raw_m5: list[dict],
                           now: datetime, *, interval_minutes: int = 5) -> dict:
    """Process only newly closed M5 candles for each non-terminal journal entry.

    last_checked stores the last processed candle timestamp, not wall-clock
    scan time. This prevents a restart from replaying old bars or skipping the
    next candle simply because its start timestamp precedes the scan time.
    """
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if not isinstance(raw_m5, list):
        raise ValueError("raw_m5 must be a list")
    candles = parse_closed_candles(raw_m5, now, interval_minutes)
    state = load_positions(path)
    reports = []
    for position in state["positions"]:
        if position["status"] in {"STOP_TOUCHED", "TP2_TOUCHED"}:
            continue
        last_checked = position.get("last_checked")
        if last_checked:
            try:
                boundary = datetime.fromisoformat(last_checked.replace("Z", "+00:00"))
                if boundary.tzinfo is None or boundary.utcoffset() is None:
                    raise ValueError
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError("Position last_checked timestamp is invalid") from exc
            pending = [c for c in candles
                       if datetime.fromisoformat(c.time.replace("Z", "+00:00")) > boundary]
        else:
            pending = candles
        if not pending:
            continue
        result = monitor_position(
            position["direction"], position["entry"], position["stop"],
            position["target1"], position["target2"], pending,
            partial_taken=position["partial_taken"],
        )
        if result.get("status") == "WAIT":
            reports.append({"position_id": position["position_id"],
                            "status": "WAIT", "reason": result.get("reason")})
            continue
        saved = record_monitoring(path, position["position_id"], result, now)
        reports.append({
            "position_id": position["position_id"],
            "status": saved["status"],
            "monitor_status": result["status"],
            "new_events": saved["new_events"],
            "last_closed_candle": result.get("last_closed_candle"),
        })
    return {
        "status": "MONITORED" if reports else "NO_OPEN_POSITIONS_OR_NEW_CANDLES",
        "closed_m5_candles": len(candles),
        "positions": reports,
        "note": "Alert-only; no broker execution or automatic position discovery.",
    }
