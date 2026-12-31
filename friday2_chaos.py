"""Deterministic, fail-closed volatility anomaly detector for F.R.I.D.A.Y. 2.0.

This module is read-only. It does not predict direction or authorize execution.
"""
from __future__ import annotations

from math import isfinite
from statistics import median

from friday2_core import Candle


def assess_market_chaos(
    candles: list[Candle],
    baseline_window: int = 20,
    watch_candles: int = 3,
    spike_multiple: float = 3.0,
    expansion_multiple: float = 2.5,
    gap_multiple: float = 1.5,
) -> dict:
    """Flag exceptional recent range/gap expansion against prior M5 history.

    The baseline excludes the watched candles to avoid diluting an event with
    the very volatility being measured. Insufficient or malformed history is
    UNAVAILABLE (never CLEAR). Thresholds are explicit and testable.
    """
    if (not isinstance(baseline_window, int) or isinstance(baseline_window, bool)
            or baseline_window < 20):
        return {"status": "UNAVAILABLE", "reason": "baseline_window must be an integer >= 20"}
    if (not isinstance(watch_candles, int) or isinstance(watch_candles, bool)
            or watch_candles < 1 or watch_candles > 5):
        return {"status": "UNAVAILABLE", "reason": "watch_candles must be between 1 and 5"}
    thresholds = (spike_multiple, expansion_multiple, gap_multiple)
    if any(isinstance(x, bool) or not isinstance(x, (int, float))
           or not isfinite(x) or x <= 0 for x in thresholds):
        return {"status": "UNAVAILABLE", "reason": "Chaos thresholds must be finite positive numbers"}
    if not isinstance(candles, list) or len(candles) < baseline_window + watch_candles:
        return {
            "status": "UNAVAILABLE",
            "reason": f"Need at least {baseline_window + watch_candles} closed M5 candles",
        }

    previous_time = None
    ranges = []
    for candle in candles:
        if not isinstance(candle, Candle):
            return {"status": "UNAVAILABLE", "reason": "Malformed candle object"}
        try:
            from datetime import datetime
            stamp = datetime.fromisoformat(candle.time.replace("Z", "+00:00"))
            values = (candle.open, candle.high, candle.low, candle.close)
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError("naive timestamp")
            if previous_time is not None and stamp <= previous_time:
                raise ValueError("unordered or duplicate timestamps")
            if any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not isfinite(v) or v <= 0 for v in values):
                raise ValueError("invalid OHLC")
            if (candle.low > min(candle.open, candle.close)
                    or candle.high < max(candle.open, candle.close)
                    or candle.low > candle.high):
                raise ValueError("inconsistent OHLC")
            previous_time = stamp
            prior_close = ranges[-1][1] if ranges else None
            true_range = candle.high - candle.low
            if prior_close is not None:
                true_range = max(true_range, abs(candle.high - prior_close),
                                 abs(candle.low - prior_close))
            ranges.append((true_range, candle.close, candle.open, prior_close))
        except (AttributeError, TypeError, ValueError, OverflowError) as exc:
            return {"status": "UNAVAILABLE", "reason": f"Invalid candle history: {exc}"}

    baseline_rows = ranges[-(baseline_window + watch_candles):-watch_candles]
    baseline = median(row[0] for row in baseline_rows)
    if not isfinite(baseline) or baseline <= 0:
        return {"status": "UNAVAILABLE", "reason": "Historical volatility baseline is zero or invalid"}

    watched = ranges[-watch_candles:]
    watched_ranges = [row[0] for row in watched]
    max_ratio = max(watched_ranges) / baseline
    expansion_ratio = median(watched_ranges) / baseline
    gap_ratio = max(
        (abs(row[2] - row[3]) / baseline for row in watched if row[3] is not None),
        default=0.0,
    )
    reasons = []
    if max_ratio >= spike_multiple:
        reasons.append(f"single-candle range {max_ratio:.2f}x baseline")
    if expansion_ratio >= expansion_multiple:
        reasons.append(f"recent median range {expansion_ratio:.2f}x baseline")
    if gap_ratio >= gap_multiple:
        reasons.append(f"open gap {gap_ratio:.2f}x baseline")

    return {
        "status": "CHAOS" if reasons else "CLEAR",
        "reason": "; ".join(reasons) if reasons else "Recent M5 volatility is within configured limits",
        "baseline_range": round(baseline, 5),
        "max_recent_range_multiple": round(max_ratio, 3),
        "recent_median_range_multiple": round(expansion_ratio, 3),
        "max_open_gap_multiple": round(gap_ratio, 3),
        "thresholds": {
            "spike_multiple": spike_multiple,
            "expansion_multiple": expansion_multiple,
            "gap_multiple": gap_multiple,
        },
        "watch_candles": watch_candles,
    }
