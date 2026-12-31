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
