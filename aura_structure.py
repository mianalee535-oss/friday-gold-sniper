"""A.U.R.A. causal price-structure and failed-breakout observations.
OHLC patterns do not prove resting liquidity, stop orders, or institutional activity.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping, Sequence


def _finite_number(value) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


@dataclass(frozen=True)
class PriceEvent:
    index: int
    event: str
    reference_level: float
    observed_close: float
    explanation: str
    confidence: str = "UNRATED"
    research_only: bool = True


@dataclass(frozen=True)
class StructureReport:
    state: str
    events: tuple[PriceEvent, ...]
    bars_scanned: int
    lookback: int
    caveat: str = "OHLC pattern only; not proof of order-book liquidity, stop runs, institutional intent, or future direction."


def _finite_number(value: object) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _parse_close_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None
    try:
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(datetime.timezone.utc)
    except (ValueError, OverflowError):
        return None


def detect_price_events(bars: Sequence[Mapping], lookback: int = 20) -> StructureReport:
    """Compare each bar only with the preceding lookback bars."""
    if not isinstance(lookback, int) or isinstance(lookback, bool) or lookback < 5:
        return StructureReport("UNAVAILABLE", (), 0, lookback if isinstance(lookback, int) else 0)
    if not isinstance(bars, (list, tuple)) or len(bars) <= lookback:
        return StructureReport("UNAVAILABLE", (), len(bars) if isinstance(bars, (list, tuple)) else 0, lookback)
    previous_time = None
    clean = []
    for bar in bars:
        if not isinstance(bar, Mapping):
            return StructureReport("UNAVAILABLE", (), len(clean), lookback)
        vals = [bar.get(k) for k in ("open", "high", "low", "close")]
        stamp = _parse_close_time(bar.get("close_time"))
        if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or not _finite_number(v) for v in vals)
                or stamp is None
                or (previous_time is not None and stamp <= previous_time)):
            return StructureReport("UNAVAILABLE", (), len(clean), lookback)
        o, h, l, c = vals
        if l > min(o, c) or h < max(o, c) or l > h:
            return StructureReport("UNAVAILABLE", (), len(clean), lookback)
        previous_time = stamp
        clean.append((o, h, l, c))
    events = []
    for i in range(lookback, len(clean)):
        prior = clean[i-lookback:i]
        prior_high = max(x[1] for x in prior)
        prior_low = min(x[2] for x in prior)
        _, high, low, close = clean[i]
        if high > prior_high and close <= prior_high:
            events.append(PriceEvent(i, "UPSWEEP_RECLAIM", prior_high, close,
                "Price traded above prior range high and closed back at/below it."))
        elif low < prior_low and close >= prior_low:
            events.append(PriceEvent(i, "DOWNSWEEP_RECLAIM", prior_low, close,
                "Price traded below prior range low and closed back at/above it."))
        elif close > prior_high:
            events.append(PriceEvent(i, "RANGE_BREAK_UP", prior_high, close,
                "Close finished above prior range high."))
        elif close < prior_low:
            events.append(PriceEvent(i, "RANGE_BREAK_DOWN", prior_low, close,
                "Close finished below prior range low."))
    return StructureReport("VERIFIED", tuple(events), len(clean), lookback)
