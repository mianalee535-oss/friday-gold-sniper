"""A.U.R.A. causal multi-timeframe context features.

Consumes already-validated, chronologically ordered, closed OHLC candles.
No future bars, external feeds, order-flow claims, or trade signals are used.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping, Sequence


@dataclass(frozen=True)
class TimeframeContext:
    timeframe: str
    bars_used: int
    close: float
    ema_fast: float
    ema_slow: float
    atr: float
    trend: str
    volatility: str
    structure: str
    compression: bool
    range_high: float
    range_low: float
    research_only: bool = True


@dataclass(frozen=True)
class MultiTimeframeContext:
    state: str
    contexts: tuple[TimeframeContext, ...]
    alignment: str
    reasons: tuple[str, ...]
    research_only: bool = True


def _finite_number(value) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False



def _parse_close_time(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _valid_bars(bars: Sequence[Mapping]) -> bool:
    if not isinstance(bars, (list, tuple)) or len(bars) < 30:
        return False
    previous = None
    for bar in bars:
        if not isinstance(bar, Mapping):
            return False
        values = [bar.get(k) for k in ("open", "high", "low", "close")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not _finite_number(v) for v in values):
            return False
        o, h, l, c = values
        if l > min(o, c) or h < max(o, c) or l > h:
            return False
        stamp = bar.get("close_time")
        if not isinstance(stamp, str) or not stamp:
            return False
        try:
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                return False
            parsed = parsed.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            return False
        if previous is not None and parsed <= previous:
            return False
        previous = parsed
    return True


def _ema(values, period):
    alpha = 2.0 / (period + 1.0)
    result = values[0]
    for value in values[1:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def analyse_timeframe(bars: Sequence[Mapping], timeframe: str) -> TimeframeContext | None:
    """Build a deterministic context snapshot using only supplied past bars."""
    if not isinstance(timeframe, str) or not _valid_bars(bars):
        return None
    closes = [float(x["close"]) for x in bars]
    highs = [float(x["high"]) for x in bars]
    lows = [float(x["low"]) for x in bars]
    true_ranges = []
    for i in range(1, len(bars)):
        true_ranges.append(max(highs[i] - lows[i],
                               abs(highs[i] - closes[i - 1]),
                               abs(lows[i] - closes[i - 1])))
    atr = sum(true_ranges[-14:]) / 14.0
    ema_fast = _ema(closes[-30:], 9)
    ema_slow = _ema(closes[-30:], 21)
    last = closes[-1]
    trend = ("BULLISH" if last > ema_fast > ema_slow else
             "BEARISH" if last < ema_fast < ema_slow else "RANGE_OR_MIXED")
    recent_range = max(highs[-20:]) - min(lows[-20:])
    prior_ranges = [max(highs[i - 20:i]) - min(lows[i - 20:i])
                    for i in range(20, len(bars))]
    baseline = sum(prior_ranges[-20:]) / len(prior_ranges[-20:]) if prior_ranges else 0.0
    compression = baseline > 0 and recent_range < baseline * 0.70
    baseline_atr = (sum(true_ranges[-28:-14]) / 14.0
                    if len(true_ranges) >= 28 else atr)
    volatility = ("HIGH" if baseline_atr > 0 and atr > baseline_atr * 1.5
                  else "LOW" if baseline_atr > 0 and atr < baseline_atr * 0.7
                  else "NORMAL")
    # Structure is a descriptive close-vs-prior-range state, not an order-flow claim.
    prior_high = max(highs[-21:-1])
    prior_low = min(lows[-21:-1])
    structure = ("BREAK_ABOVE_PRIOR_RANGE" if last > prior_high else
                 "BREAK_BELOW_PRIOR_RANGE" if last < prior_low else "INSIDE_PRIOR_RANGE")
    range_high = max(highs[-20:])
    range_low = min(lows[-20:])
    # Finite input prices can still overflow during subtraction, summation or
    # EMA arithmetic. Never publish a VERIFIED context containing derived inf/NaN.
    derived = (last, ema_fast, ema_slow, atr, range_high, range_low,
               recent_range, baseline, baseline_atr)
    if not all(_finite_number(value) for value in derived):
        return None
    return TimeframeContext(timeframe, len(bars), last, ema_fast, ema_slow,
                            atr, trend, volatility, structure, compression,
                            range_high, range_low)


def build_multi_timeframe_context(data: Mapping[str, Sequence[Mapping]]) -> MultiTimeframeContext:
    """Analyse supplied timeframe archives independently; never resample implicitly."""
    if not isinstance(data, Mapping) or not data:
        return MultiTimeframeContext("UNAVAILABLE", (), "UNRESOLVED",
                                     ("No timeframe archives supplied.",))
    contexts = []
    reasons = []
    for timeframe in sorted(data):
        context = analyse_timeframe(data[timeframe], timeframe)
        if context is None:
            reasons.append(f"{timeframe}: insufficient, malformed, or unordered candle history.")
        else:
            contexts.append(context)
    if reasons:
        return MultiTimeframeContext("UNAVAILABLE", tuple(contexts), "UNRESOLVED",
                                     tuple(reasons))
    directions = {x.trend for x in contexts if x.trend in {"BULLISH", "BEARISH"}}
    alignment = (next(iter(directions)) if len(directions) == 1 else
                 "CONFLICT" if len(directions) > 1 else "MIXED")
    return MultiTimeframeContext("VERIFIED", tuple(contexts), alignment,
                                 ("Timeframes analysed independently from supplied closed bars.",
                                  "Alignment is descriptive context, not a trade signal."))
