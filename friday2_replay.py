"""Leakage-safe as-of candle slicing and descriptive coverage diagnostics.

This module does not infer trading sessions or decide whether a gap is valid.
Candle timestamps are interval starts; a candle is available only after its
full interval has closed at or before the supplied decision timestamp.
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, timedelta, timezone

from friday2_core import Candle


INTERVAL_MINUTES = {"M5": 5, "M15": 15, "H1": 60, "H4": 240}


def _utc_stamp(value: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("Candle timestamp must be a non-empty string")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Candle timestamp must be valid ISO-8601") from exc
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("Candle timestamp must include a timezone")
    return stamp.astimezone(timezone.utc)


def _validated_times(candles: list[Candle], timeframe: str) -> list[datetime]:
    if timeframe not in INTERVAL_MINUTES:
        raise ValueError("Unsupported timeframe")
    if not isinstance(candles, list) or any(not isinstance(c, Candle) for c in candles):
        raise ValueError(f"{timeframe} candles must be a list of Candle objects")
    stamps = [_utc_stamp(c.time) for c in candles]
    if any(left >= right for left, right in zip(stamps, stamps[1:])):
        raise ValueError(f"{timeframe} candles must be strictly chronological")
    for candle in candles:
        values = (candle.open, candle.high, candle.low, candle.close)
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not float("-inf") < v < float("inf") or v <= 0 for v in values):
            raise ValueError(f"{timeframe} contains invalid OHLC values")
        if candle.low > min(candle.open, candle.close) or candle.high < max(
                candle.open, candle.close) or candle.low > candle.high:
            raise ValueError(f"{timeframe} contains inconsistent OHLC values")
    return stamps


def closed_candles_as_of(
    candles: list[Candle], timeframe: str, decision_time: datetime
) -> list[Candle]:
    """Return only candles whose full interval has closed by decision_time."""
    if timeframe not in INTERVAL_MINUTES:
        raise ValueError("Unsupported timeframe")
    if (not isinstance(decision_time, datetime) or decision_time.tzinfo is None
            or decision_time.utcoffset() is None):
        raise ValueError("decision_time must be timezone-aware")
    stamps = _validated_times(candles, timeframe)
    cutoff = decision_time.astimezone(timezone.utc) - timedelta(
        minutes=INTERVAL_MINUTES[timeframe]
    )
    end = bisect_right(stamps, cutoff)
    return candles[:end]


def audit_candle_coverage(candles_by_timeframe: dict[str, list[Candle]]) -> dict:
    """Describe observed gaps without assuming weekends or daily breaks."""
    if not isinstance(candles_by_timeframe, dict):
        raise ValueError("candles_by_timeframe must be an object")
    unknown = set(candles_by_timeframe) - set(INTERVAL_MINUTES)
    if unknown:
        raise ValueError("Unsupported timeframe(s): " + ", ".join(sorted(unknown)))
    report = {}
    for timeframe, candles in candles_by_timeframe.items():
        stamps = _validated_times(candles, timeframe)
        interval = timedelta(minutes=INTERVAL_MINUTES[timeframe])
        gaps = []
        irregular = 0
        for previous, current in zip(stamps, stamps[1:]):
            delta = current - previous
            if delta > interval:
                missing = delta / interval - 1
                whole = int(missing)
                aligned = missing == whole
                gaps.append({
                    "from": previous.isoformat(),
                    "to": current.isoformat(),
                    "elapsed_minutes": round(delta.total_seconds() / 60, 3),
                    "missing_interval_slots": whole if aligned else None,
                    "interval_aligned": aligned,
                })
                if not aligned:
                    irregular += 1
        report[timeframe] = {
            "candle_count": len(candles),
            "first_candle_start": stamps[0].isoformat() if stamps else None,
            "last_candle_start": stamps[-1].isoformat() if stamps else None,
            "gap_count": len(gaps),
            "irregular_gap_count": irregular,
            "gaps": gaps,
            "session_interpretation": "NOT_ASSESSED: provider session calendar is required",
        }
    return report


def replay_decision_timeline(
    candles_by_timeframe: dict[str, list[Candle]],
    evaluator,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    max_history: dict[str, int] | None = None,
) -> list[dict]:
    """Replay one decision per closed M5 candle using only as-of timeframe data.

    evaluator(decision_time, closed_by_timeframe) must be a deterministic,
    side-effect-free callable returning a dict. It is responsible for running
    the strategy detectors and downstream gates. This harness never fetches
    external data, writes state, sends alerts, or places orders.
    """
    if not isinstance(candles_by_timeframe, dict) or "M5" not in candles_by_timeframe:
        raise ValueError("M5 candles are required")
    if not callable(evaluator):
        raise ValueError("evaluator must be callable")
    if max_history is not None:
        if not isinstance(max_history, dict) or set(max_history) != set(candles_by_timeframe):
            raise ValueError("max_history must provide one limit for every supplied timeframe")
        for timeframe, limit in max_history.items():
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
                raise ValueError(f"max_history[{timeframe}] must be a positive integer")
    validated_times = {
        timeframe: _validated_times(rows, timeframe)
        for timeframe, rows in candles_by_timeframe.items()
    }
    m5 = candles_by_timeframe["M5"]
    m5_stamps = validated_times["M5"]
    if start_time is not None and (not isinstance(start_time, datetime)
                                   or start_time.tzinfo is None or start_time.utcoffset() is None):
        raise ValueError("start_time must be timezone-aware")
    if end_time is not None and (not isinstance(end_time, datetime)
                                 or end_time.tzinfo is None or end_time.utcoffset() is None):
        raise ValueError("end_time must be timezone-aware")
    start_utc = start_time.astimezone(timezone.utc) if start_time else None
    end_utc = end_time.astimezone(timezone.utc) if end_time else None
    if start_utc and end_utc and start_utc > end_utc:
        raise ValueError("start_time must not be after end_time")

    decisions = []
    for stamp in m5_stamps:
        decision_time = stamp + timedelta(minutes=INTERVAL_MINUTES["M5"])
        if start_utc and decision_time < start_utc:
            continue
        if end_utc and decision_time > end_utc:
            continue
        # Reuse the validated, sorted timestamp indexes for every decision.
        # Revalidating an entire year of candles at each M5 close is O(N^2)
        # and needlessly stalls the integrated replay. The cutoff is identical
        # to closed_candles_as_of(): a candle is visible only after full close.
        cutoff_by_timeframe = {
            timeframe: decision_time - timedelta(minutes=INTERVAL_MINUTES[timeframe])
            for timeframe in candles_by_timeframe
        }
        as_of = {}
        for timeframe, rows in candles_by_timeframe.items():
            end_index = bisect_right(
                validated_times[timeframe], cutoff_by_timeframe[timeframe]
            )
            start_index = (max(0, end_index - max_history[timeframe])
                           if max_history is not None else 0)
            as_of[timeframe] = rows[start_index:end_index]
        result = evaluator(decision_time, as_of)
        if not isinstance(result, dict):
            raise ValueError("evaluator must return a dict for every decision")
        decisions.append({
            "decision_time": decision_time.isoformat(),
            "available_candles": {tf: len(rows) for tf, rows in as_of.items()},
            "result": result,
        })
    return decisions
