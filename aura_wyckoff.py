"""A.U.R.A. conservative Wyckoff-style OHLC event hypotheses.

These labels describe price patterns only. They do not establish accumulation,
distribution, composite-operator activity, hidden liquidity, or future direction.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping, Sequence


@dataclass(frozen=True)
class WyckoffEvent:
    index: int
    event: str
    reference_level: float
    close: float
    explanation: str
    research_only: bool = True
    confidence: str = "UNRATED"


@dataclass(frozen=True)
class WyckoffReport:
    state: str
    events: tuple[WyckoffEvent, ...]
    bars_scanned: int
    lookback: int
    caveat: str = (
        "OHLC pattern hypothesis only; not proof of accumulation, distribution, "
        "institutional activity, order flow, or future direction."
    )


def _finite_number(value: object) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None
    try:
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def detect_wyckoff_events(
    bars: Sequence[Mapping], lookback: int = 20
) -> WyckoffReport:
    """Detect spring/upthrust and strength/weakness breaks vs prior bars only."""
    if (not isinstance(lookback, int) or isinstance(lookback, bool)
            or lookback < 10):
        return WyckoffReport("UNAVAILABLE", (), 0,
                             lookback if isinstance(lookback, int) else 0)
    if not isinstance(bars, (list, tuple)) or len(bars) <= lookback:
        count = len(bars) if isinstance(bars, (list, tuple)) else 0
        return WyckoffReport("UNAVAILABLE", (), count, lookback)

    clean = []
    previous_time = None
    for bar in bars:
        if not isinstance(bar, Mapping):
            return WyckoffReport("UNAVAILABLE", (), len(clean), lookback)
        values = tuple(bar.get(key) for key in ("open", "high", "low", "close"))
        stamp = bar.get("close_time")
        if (any(isinstance(v, bool) or not isinstance(v, (int, float))
                or not _finite_number(v) for v in values)
                or (stamp := _valid_time(stamp)) is None
                or (previous_time is not None and stamp <= previous_time)):
            return WyckoffReport("UNAVAILABLE", (), len(clean), lookback)
        opened, high, low, closed = values
        if low > min(opened, closed) or high < max(opened, closed) or low > high:
            return WyckoffReport("UNAVAILABLE", (), len(clean), lookback)
        clean.append((high, low, closed))
        previous_time = stamp

    events = []
    for index in range(lookback, len(clean)):
        prior = clean[index - lookback:index]
        reference_high = max(item[0] for item in prior)
        reference_low = min(item[1] for item in prior)
        high, low, close = clean[index]
        if low < reference_low and close > reference_low:
            event, level = "SPRING_HYPOTHESIS", reference_low
            explanation = "Price probed below the prior range low and closed back above it."
        elif high > reference_high and close < reference_high:
            event, level = "UPTHRUST_HYPOTHESIS", reference_high
            explanation = "Price probed above the prior range high and closed back below it."
        elif close > reference_high:
            event, level = "SIGN_OF_STRENGTH_HYPOTHESIS", reference_high
            explanation = "Candle closed above the prior range high."
        elif close < reference_low:
            event, level = "SIGN_OF_WEAKNESS_HYPOTHESIS", reference_low
            explanation = "Candle closed below the prior range low."
        else:
            continue
        events.append(WyckoffEvent(index, event, float(level), float(close), explanation))

    return WyckoffReport("VERIFIED", tuple(events), len(clean), lookback)
