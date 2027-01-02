"""A.U.R.A. market-data integrity gate.

Validates supplied OHLC candles before any detector may consume them.
This module does not fetch data, infer missing prices, or create signals.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from itertools import islice
from typing import Iterable, Mapping


_ALLOWED_SIDES = {"BID", "ASK", "MID"}
_ALLOWED_INTERVALS = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800,
                      "H1": 3600, "H4": 14400, "D1": 86400}


@dataclass(frozen=True)
class MarketDataReport:
    state: str
    instrument: str | None
    interval: str | None
    price_side: str | None
    accepted_candles: int
    issues: tuple[str, ...]
    first_open_time: str | None = None
    last_close_time: str | None = None
    research_only: bool = True


def _is_finite_number(value):
    try:
        return math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _parse_time(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    try:
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def validate_market_data(candles: Iterable[Mapping], *, instrument: str,
                         interval: str, price_side: str, as_of: str,
                         volume_provenance: str = "UNAVAILABLE",
                         max_gap_seconds: int | None = None,
                         max_candles: int = 10000) -> MarketDataReport:
    """Fail closed on malformed, inconsistent, future, or non-chronological data.

    Candle schema: open_time, close_time (timezone-aware ISO-8601), open,
    high, low, close, and optional volume. Candle close_time must be <= as_of.
    The caller must explicitly state the instrument, interval and price side.
    """
    issues = []
    if not isinstance(instrument, str) or not instrument.strip():
        issues.append("Instrument identity is missing.")
    if not isinstance(interval, str) or interval not in _ALLOWED_INTERVALS:
        issues.append("Unsupported or missing candle interval.")
    if not isinstance(price_side, str) or price_side not in _ALLOWED_SIDES:
        issues.append("Price side must be explicitly BID, ASK, or MID.")
    if (not isinstance(volume_provenance, str) or
            volume_provenance not in {"TICK", "REAL", "BROKER", "UNAVAILABLE"}):
        issues.append("Volume provenance is not recognised.")
    if (isinstance(max_candles, bool) or not isinstance(max_candles, int)
            or max_candles < 1):
        issues.append("max_candles must be a positive integer.")
        max_candles = 10000
    if (max_gap_seconds is not None and
            (isinstance(max_gap_seconds, bool) or not isinstance(max_gap_seconds, int)
             or max_gap_seconds < 1)):
        issues.append("max_gap_seconds must be a positive integer when supplied.")
    cutoff = _parse_time(as_of)
    if cutoff is None:
        issues.append("as_of must be a timezone-aware ISO-8601 timestamp.")

    try:
        rows = list(islice(iter(candles), max_candles + 1))
        if len(rows) > max_candles:
            issues.append(f"Candle collection exceeds the {max_candles}-candle limit.")
            rows = rows[:max_candles]
    except Exception:
        rows = []
        issues.append("Candle collection is not readable.")
    if not rows:
        issues.append("No candles supplied.")

    previous_open = None
    previous_close = None
    first_open = None
    last_close = None
    accepted = 0
    duration = _ALLOWED_INTERVALS.get(interval) if isinstance(interval, str) else None
    seen = set()

    for index, candle in enumerate(rows):
        if not isinstance(candle, Mapping):
            issues.append(f"Candle {index}: record is not a mapping.")
            continue
        try:
            opened = _parse_time(candle.get("open_time"))
            closed = _parse_time(candle.get("close_time"))
            values = [candle.get(k) for k in ("open", "high", "low", "close")]
            volume = candle.get("volume")
        except Exception:
            issues.append(f"Candle {index}: record fields are not readable.")
            continue
        if opened is None or closed is None:
            issues.append(f"Candle {index}: invalid or timezone-naive timestamp.")
            continue
        if closed <= opened:
            issues.append(f"Candle {index}: close_time must be after open_time.")
            continue
        if duration is not None and (closed - opened).total_seconds() != duration:
            issues.append(f"Candle {index}: duration does not match {interval}.")
            continue
        if cutoff is not None and closed > cutoff:
            issues.append(f"Candle {index}: candle is not closed as of the supplied cutoff.")
            continue
        key = opened
        if key in seen:
            issues.append(f"Candle {index}: duplicate open_time.")
            continue
        seen.add(key)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in values):
            issues.append(f"Candle {index}: OHLC values must be numeric.")
            continue
        o, h, l, c = values
        if not all(_is_finite_number(v) for v in values):
            issues.append(f"Candle {index}: OHLC values must be finite.")
            continue
        if l > min(o, c) or h < max(o, c) or l > h:
            issues.append(f"Candle {index}: OHLC relationships are inconsistent.")
            continue
        if volume is not None and (isinstance(volume, bool)
                                   or not isinstance(volume, (int, float))
                                   or not _is_finite_number(volume)
                                   or volume < 0):
            issues.append(f"Candle {index}: volume must be finite and non-negative.")
            continue
        if previous_open is not None and opened <= previous_open:
            issues.append(f"Candle {index}: candles are not strictly chronological.")
            continue
        if previous_close is not None and opened < previous_close:
            issues.append(f"Candle {index}: candle time ranges overlap.")
            continue
        if (previous_close is not None and max_gap_seconds is not None
                and (opened - previous_close).total_seconds() > max_gap_seconds):
            issues.append(f"Candle {index}: gap exceeds configured {max_gap_seconds}s coverage limit.")
            continue
        previous_open, previous_close = opened, closed
        first_open = first_open or opened
        last_close = closed
        accepted += 1

    if issues or accepted != len(rows):
        return MarketDataReport(
            "UNAVAILABLE", instrument if isinstance(instrument, str) else None,
            interval if isinstance(interval, str) else None,
            price_side if isinstance(price_side, str) else None,
            accepted, tuple(issues or ["Not all candles passed validation."]),
            first_open.isoformat() if first_open else None,
            last_close.isoformat() if last_close else None)
    return MarketDataReport(
        "VERIFIED", instrument, interval, price_side, accepted, (),
        first_open.isoformat() if first_open else None,
        last_close.isoformat() if last_close else None)
