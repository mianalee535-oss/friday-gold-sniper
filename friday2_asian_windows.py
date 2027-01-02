"""Causal completeness diagnostics for competing Muscat Asian-session windows.

The module compares the provisional 00:00-08:00 window with the user's
08:00-12:00 window. It reports observed coverage only; it does not attest
broker session definitions or infer missing bars as market closures.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from friday2_core import Candle

MUSCAT = ZoneInfo("Asia/Muscat")
DEFAULT_WINDOWS = {"PROVISIONAL_00_08": (0, 8), "USER_08_12": (8, 12)}


def compare_asian_windows(candles: list[Candle], windows: dict | None = None) -> dict:
    """Compare exact M5 timestamp coverage and range for each configured window.

    Candle timestamps are interval starts. A window is complete only when all
    expected five-minute starts are present and the last expected candle has
    closed. No interpolation, sorting, or session-gap assumptions are made.
    """
    windows = DEFAULT_WINDOWS if windows is None else windows
    if not isinstance(candles, list) or not candles:
        raise ValueError("candles must be a non-empty M5 list")
    if not isinstance(windows, dict) or not windows:
        raise ValueError("windows must be a non-empty mapping")
    parsed = []
    previous = None
    for index, candle in enumerate(candles):
        if not isinstance(candle, Candle):
            raise ValueError(f"candle {index} must be a Candle")
        try:
            stamp = datetime.fromisoformat(candle.time.replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError(f"candle {index} timestamp is invalid") from exc
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError(f"candle {index} timestamp must be timezone-aware")
        stamp = stamp.astimezone(MUSCAT)
        if previous is not None and stamp <= previous:
            raise ValueError("M5 candles must be strictly chronological")
        values = (candle.open, candle.high, candle.low, candle.close)
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not float("-inf") < v < float("inf") or v <= 0 for v in values):
            raise ValueError(f"candle {index} has invalid OHLC")
        if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close) or candle.low > candle.high:
            raise ValueError(f"candle {index} has inconsistent OHLC")
        parsed.append((stamp, candle))
        previous = stamp

    latest_date = parsed[-1][0].date()
    reports = {}
    for name, hours in windows.items():
        if (not isinstance(name, str) or not name or not isinstance(hours, (tuple, list))
                or len(hours) != 2 or any(isinstance(x, bool) or not isinstance(x, int) for x in hours)):
            raise ValueError("each window must be a named pair of integer hours")
        start_hour, end_hour = hours
        if not 0 <= start_hour < end_hour <= 24:
            raise ValueError("window hours must satisfy 0 <= start < end <= 24")
        start = datetime(latest_date.year, latest_date.month, latest_date.day,
                         start_hour, 0, tzinfo=MUSCAT)
        end = datetime(latest_date.year, latest_date.month, latest_date.day,
                       0, 0, tzinfo=MUSCAT) + timedelta(hours=end_hour)
        expected = [start + timedelta(minutes=5 * i)
                    for i in range((end_hour - start_hour) * 12)]
        observed = {stamp: candle for stamp, candle in parsed
                    if start <= stamp < end}
        missing = [stamp.isoformat() for stamp in expected if stamp not in observed]
        completed_by_time = parsed[-1][0] >= expected[-1]
        complete = not missing and completed_by_time
        selected = [observed[stamp] for stamp in expected if stamp in observed]
        reports[name] = {
            "window_muscat": [start_hour, end_hour],
            "expected_m5_bars": len(expected),
            "observed_m5_bars": len(selected),
            "missing_m5_bars": len(missing),
            "missing_timestamps": missing,
            "last_expected_candle_closed": completed_by_time,
            "complete": complete,
            "high": max((c.high for c in selected), default=None),
            "low": min((c.low for c in selected), default=None),
            "range_points": round(max(c.high for c in selected) - min(c.low for c in selected), 5) if selected else None,
            "status": "COMPLETE_OBSERVED" if complete else "INCOMPLETE_OR_NOT_YET_CLOSED",
            "attestation": "NOT_ATTESTED: Muscat research window only; broker/session equivalence not established",
        }
    return {
        "date_muscat": latest_date.isoformat(),
        "timezone": "Asia/Muscat",
        "windows": reports,
        "comparison_policy": "Exact M5 timestamp coverage; no gap filling or inferred market closures",
        "live_trading_approved": False,
    }
