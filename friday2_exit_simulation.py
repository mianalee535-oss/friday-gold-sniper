"""Auditable, conservative OHLC exit-path simulation for research replay.

This module models partial TP1, remaining-position TP2/stop exits and records
an event ledger. It is not a broker fill model and does not model spread,
commission, slippage, gaps, queueing or intrabar price paths.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from friday2_core import Candle


def _timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _finite_number(value: object, field: str) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise ValueError(f"{field} must be a finite number")
    return float(value)


def _unavailable_gap(previous: datetime, current: datetime, realized_r: float,
                     remaining: float, tp1_taken: bool, events: list[dict]) -> dict:
    elapsed = (current - previous).total_seconds() / 60
    return {
        "status": "UNAVAILABLE",
        "reason": "M5 archive has a timestamp gap; session closure is not attested",
        "realized_r": round(realized_r, 4),
        "tp1_taken": tp1_taken,
        "remaining_fraction": round(remaining, 8),
        "exit_time": None,
        "events": events,
        "coverage_gap": {
            "from": previous.isoformat(),
            "to": current.isoformat(),
            "elapsed_minutes": round(elapsed, 3),
            "expected_interval_minutes": 5,
        },
        "execution_model": "IDEALIZED_OHLC_R_ONLY_NOT_BROKER_EXECUTION",
    }


def simulate_exit_path(signal: dict, future_candles: list[Candle],
                       partial_fraction: float = 0.5) -> dict:
    """Simulate exits using only contiguous M5 bars after the frozen signal.

    A missing five-minute bar makes the remaining path UNAVAILABLE rather than
    OPEN or CLOSED. The runner has no attested session calendar to distinguish
    a legitimate market closure from missing archive data. OHLC ambiguity is
    resolved conservatively: a stop takes precedence over targets in a bar.
    """
    if not isinstance(signal, dict):
        raise ValueError("signal must be an object")
    if signal.get("timeframe", "M5") != "M5":
        raise ValueError("exit simulation currently requires an M5 signal")
    direction = signal.get("direction")
    if direction not in ("BUY", "SELL"):
        raise ValueError("signal direction must be BUY or SELL")
    entry = _finite_number(signal.get("entry"), "entry")
    stop = _finite_number(signal.get("stop"), "stop")
    target1 = _finite_number(signal.get("target1"), "target1")
    target2 = _finite_number(signal.get("target2"), "target2")
    signal_time = _timestamp(signal.get("candle_time"), "signal.candle_time")
    if min(entry, stop, target1, target2) <= 0:
        raise ValueError("signal price levels must be strictly positive")
    partial_fraction = _finite_number(partial_fraction, "partial_fraction")
    if not 0 < partial_fraction < 1:
        raise ValueError("partial_fraction must be strictly between 0 and 1")
    if direction == "BUY" and not stop < entry < target1 < target2:
        raise ValueError("BUY levels must satisfy stop < entry < target1 < target2")
    if direction == "SELL" and not target2 < target1 < entry < stop:
        raise ValueError("SELL levels must satisfy target2 < target1 < entry < stop")
    if not isinstance(future_candles, list):
        raise ValueError("future_candles must be a list")

    # Validate the entire supplied sequence before classifying any coverage gap.
    # This prevents an early gap from hiding a later duplicate/out-of-order bar.
    validation_previous = signal_time
    for index, candle in enumerate(future_candles):
        if not isinstance(candle, Candle):
            raise ValueError(f"future candle {index} must be a Candle")
        stamp = _timestamp(candle.time, f"future candle {index}.time")
        if stamp <= signal_time:
            raise ValueError("future candle must start after the signal M5 candle closes")
        if stamp <= validation_previous:
            raise ValueError("future candles must be strictly chronological")
        validation_previous = stamp
        o = _finite_number(candle.open, f"future candle {index}.open")
        h = _finite_number(candle.high, f"future candle {index}.high")
        low = _finite_number(candle.low, f"future candle {index}.low")
        close = _finite_number(candle.close, f"future candle {index}.close")
        if min(o, h, low, close) <= 0 or low > min(o, close) or h < max(o, close) or low > h:
            raise ValueError(f"future candle {index} has invalid OHLC")

    risk = abs(entry - stop)
    target1_r = abs(target1 - entry) / risk
    target2_r = abs(target2 - entry) / risk
    previous_bar_start = signal_time
    events = []
    remaining = 1.0
    realized_r = 0.0
    tp1_taken = False

    for index, candle in enumerate(future_candles):
        if not isinstance(candle, Candle):
            raise ValueError(f"future candle {index} must be a Candle")
        stamp = _timestamp(candle.time, f"future candle {index}.time")
        if stamp <= signal_time:
            raise ValueError("future candle must start after the signal M5 candle closes")
        if stamp <= previous_bar_start:
            raise ValueError("future candles must be strictly chronological")
        elapsed_minutes = (stamp - previous_bar_start).total_seconds() / 60
        if elapsed_minutes != 5:
            return _unavailable_gap(
                previous_bar_start, stamp, realized_r, remaining, tp1_taken, events
            )
        previous_bar_start = stamp
        o = _finite_number(candle.open, f"future candle {index}.open")
        h = _finite_number(candle.high, f"future candle {index}.high")
        low = _finite_number(candle.low, f"future candle {index}.low")
        close = _finite_number(candle.close, f"future candle {index}.close")
        if min(o, h, low, close) <= 0 or low > min(o, close) or h < max(o, close) or low > h:
            raise ValueError(f"future candle {index} has invalid OHLC")

        if direction == "BUY":
            stop_hit, tp1_hit, tp2_hit = low <= stop, h >= target1, h >= target2
        else:
            stop_hit, tp1_hit, tp2_hit = h >= stop, low <= target1, low <= target2

        if stop_hit:
            loss_r = -remaining
            realized_r += loss_r
            events.append({
                "type": "STOP", "time": candle.time,
                "fraction": round(remaining, 8), "realized_r": round(loss_r, 4),
                "reason": "STOP_FIRST_OHLC_AMBIGUITY",
            })
            return {
                "status": "TP1_THEN_STOP" if tp1_taken else "STOP",
                "realized_r": round(realized_r, 4), "tp1_taken": tp1_taken,
                "remaining_fraction": 0.0, "exit_time": candle.time,
                "events": events,
                "path_assumption": "Stop is prioritized over any target touched in the same candle.",
                "execution_model": "IDEALIZED_OHLC_R_ONLY_NOT_BROKER_EXECUTION",
            }

        if tp1_hit and not tp1_taken:
            booked = partial_fraction * target1_r
            realized_r += booked
            remaining -= partial_fraction
            tp1_taken = True
            events.append({
                "type": "TP1", "time": candle.time,
                "fraction": partial_fraction, "realized_r": round(booked, 4),
                "remaining_fraction": round(remaining, 8),
            })

        if tp2_hit:
            booked = remaining * target2_r
            realized_r += booked
            events.append({
                "type": "TP2", "time": candle.time,
                "fraction": round(remaining, 8), "realized_r": round(booked, 4),
                "remaining_fraction": 0.0,
            })
            return {
                "status": "TP2", "realized_r": round(realized_r, 4),
                "tp1_taken": tp1_taken, "remaining_fraction": 0.0,
                "exit_time": candle.time, "events": events,
                "path_assumption": "TP1 precedes TP2 when both targets are touched and stop is not touched.",
                "execution_model": "IDEALIZED_OHLC_R_ONLY_NOT_BROKER_EXECUTION",
            }

    return {
        "status": "OPEN", "realized_r": round(realized_r, 4),
        "tp1_taken": tp1_taken, "remaining_fraction": round(remaining, 8),
        "exit_time": None, "events": events,
        "path_assumption": "No forced liquidation at end of supplied horizon; supplied M5 bars were contiguous.",
        "execution_model": "IDEALIZED_OHLC_R_ONLY_NOT_BROKER_EXECUTION",
    }
