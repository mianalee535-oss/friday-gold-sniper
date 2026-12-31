"""F.R.I.D.A.Y. 2.0 trap diagnostics: false breakouts and failed retests.

Trap events are warnings only. They never create or execute a trade.
"""
from __future__ import annotations

from datetime import datetime
from math import isfinite
from friday2_core import Candle, swing_points


def _valid(candles: list[Candle]) -> bool:
    if not isinstance(candles, list) or len(candles) < 12:
        return False
    previous = None
    for c in candles:
        if not isinstance(c, Candle):
            return False
        values = (c.open, c.high, c.low, c.close)
        if any(not isinstance(v, (int, float)) or isinstance(v, bool)
               or not isfinite(v) or v <= 0 for v in values):
            return False
        if c.low > min(c.open, c.close) or c.high < max(c.open, c.close) or c.low > c.high:
            return False
        try:
            stamp = datetime.fromisoformat(c.time.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return False
        if stamp.tzinfo is None or (previous is not None and stamp <= previous):
            return False
        previous = stamp
    return True


def detect_trap(candles: list[Candle], atr_value: float,
                lookback: int = 40, retest_window: int = 20) -> dict:
    """Flag a latest-candle false breakout or failed retest against prior swings.

    Levels are derived only from candles before the event. A false breakout
    wicks beyond a confirmed swing and closes back through it. A failed retest
    follows a real close-confirmed breakout and then closes back through the
    broken level. No event is inferred from an intrabar/forming candle.
    """
    if not _valid(candles):
        return {"status": "UNAVAILABLE", "reason": "Invalid or insufficient closed-candle history"}
    if (not isinstance(atr_value, (int, float)) or isinstance(atr_value, bool)
            or not isfinite(atr_value) or atr_value <= 0):
        return {"status": "UNAVAILABLE", "reason": "Invalid ATR"}
    if not isinstance(lookback, int) or isinstance(lookback, bool) or not 10 <= lookback <= 100:
        return {"status": "UNAVAILABLE", "reason": "Lookback must be 10 to 100"}
    if not isinstance(retest_window, int) or isinstance(retest_window, bool) or not 1 <= retest_window <= 20:
        return {"status": "UNAVAILABLE", "reason": "Retest window must be 1 to 20"}

    latest = candles[-1]
    prior_start = max(0, len(candles) - lookback - 1)
    prior_end = len(candles) - 1
    # Compute swings once. A swing at index j is only confirmed after j+2;
    # every consumer below applies that strict causal cutoff, so later bars
    # cannot leak into an earlier breakout decision.
    all_highs, all_lows = swing_points(candles)
    highs = [(j, level) for j, level in all_highs
             if prior_start + 2 <= j < prior_end - 2]
    lows = [(j, level) for j, level in all_lows
            if prior_start + 2 <= j < prior_end - 2]
    tolerance = max(float(atr_value) * 0.10, 0.01)
    events = []

    for _, level in highs:
        if latest.high > level + tolerance and latest.close < level:
            events.append({"type": "FALSE_BREAKOUT", "direction": "BEARISH_TRAP",
                           "level": round(level, 2), "event_candle": latest.time,
                           "wick_beyond": round(latest.high - level, 3),
                           "reason": "Price broke above a prior swing high intrabar but closed back below it"})
    for _, level in lows:
        if latest.low < level - tolerance and latest.close > level:
            events.append({"type": "FALSE_BREAKOUT", "direction": "BULLISH_TRAP",
                           "level": round(level, 2), "event_candle": latest.time,
                           "wick_beyond": round(level - latest.low, 3),
                           "reason": "Price broke below a prior swing low intrabar but closed back above it"})

    # A failed retest is only valid when a prior candle first closed beyond
    # the level and the latest candle has now closed back through that level.
    for i in range(max(5, len(candles) - retest_window - 1), len(candles) - 1):
        breakout = candles[i]
        # Only swings confirmed strictly before this breakout candle are
        # eligible. Their right-hand confirmation bars are therefore also
        # strictly in the past; cached full-series points remain causal.
        pre_highs = [(j, level) for j, level in all_highs if 2 <= j < i - 2]
        pre_lows = [(j, level) for j, level in all_lows if 2 <= j < i - 2]
        for _, level in pre_highs:
            if breakout.close > level + tolerance and breakout.close > breakout.open:
                if latest.high >= level - tolerance and latest.close < level:
                    events.append({"type": "FAILED_RETEST", "direction": "BEARISH_TRAP",
                                   "level": round(level, 2), "breakout_candle": breakout.time,
                                   "event_candle": latest.time,
                                   "reason": "Upside breakout retest failed and closed back below the level"})
        for _, level in pre_lows:
            if breakout.close < level - tolerance and breakout.close < breakout.open:
                if latest.low <= level + tolerance and latest.close > level:
                    events.append({"type": "FAILED_RETEST", "direction": "BULLISH_TRAP",
                                   "level": round(level, 2), "breakout_candle": breakout.time,
                                   "event_candle": latest.time,
                                   "reason": "Downside breakout retest failed and closed back above the level"})

    directions = {e["direction"] for e in events}
    if len(directions) > 1:
        return {"status": "NO_TRADE", "reason": "Conflicting trap directions at the same decision point",
                "events": events}
    if events:
        # Prefer failed retest because it contains a prior confirmed breakout lifecycle.
        selected = next((e for e in events if e["type"] == "FAILED_RETEST"), events[0])
        return {"status": "TRAP_WARNING", "events": events, "primary_event": selected,
                "entry_block": True,
                "reason": "Potential trap detected; block fresh entries in the trapped direction until re-evaluated"}
    return {"status": "CLEAR", "events": [], "entry_block": False,
            "reason": "No confirmed false breakout or failed retest on the latest closed candle"}
