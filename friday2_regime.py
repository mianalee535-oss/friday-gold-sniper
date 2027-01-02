"""F.R.I.D.A.Y. 2.0 causal market-regime intelligence.

Consumes validated, chronologically ordered, closed Candle objects only.
It is informational research context, never a standalone trade signal/filter.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping

from friday2_core import Candle


@dataclass(frozen=True)
class RegimeResult:
    status: str
    timeframe: str
    regime: str
    direction: str
    volatility: str
    compression: bool
    transition: bool
    close: float | None
    atr: float | None
    atr_ratio: float | None
    ema_fast: float | None
    ema_slow: float | None
    range_high: float | None
    range_low: float | None
    bars_used: int
    reasons: tuple[str, ...]
    research_only: bool = True


@dataclass(frozen=True)
class MultiTimeframeRegime:
    status: str
    regime: str
    alignment: str
    timeframes: tuple[RegimeResult, ...]
    reasons: tuple[str, ...]
    research_only: bool = True


def _finite(value) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_candles(candles) -> bool:
    if not isinstance(candles, list) or len(candles) < 60:
        return False
    previous = None
    for candle in candles:
        if not isinstance(candle, Candle):
            return False
        values = (candle.open, candle.high, candle.low, candle.close)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not _finite(v)
               or v <= 0 for v in values):
            return False
        if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close) or candle.low > candle.high:
            return False
        if not isinstance(candle.time, str):
            return False
        try:
            stamp = datetime.fromisoformat(candle.time.replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                return False
            stamp = stamp.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            return False
        if previous is not None and stamp <= previous:
            return False
        previous = stamp
    return True


def _ema(values: list[float], period: int) -> float:
    alpha = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    for price in values[period:]:
        value = price * alpha + value * (1.0 - alpha)
    return value


def classify_market_regime(candles: list[Candle], timeframe: str) -> RegimeResult:
    """Return trend/range/volatility/compression/transition context or UNAVAILABLE."""
    if not isinstance(timeframe, str) or not timeframe.strip() or not _valid_candles(candles):
        return RegimeResult(
            "UNAVAILABLE", timeframe if isinstance(timeframe, str) else "UNKNOWN",
            "UNRESOLVED", "UNRESOLVED", "UNRESOLVED", False, False,
            None, None, None, None, None, None, None,
            len(candles) if isinstance(candles, list) else 0,
            ("At least 60 valid, ordered, timezone-aware closed candles are required.",))
    try:
        closes = [float(c.close) for c in candles]
        highs = [float(c.high) for c in candles]
        lows = [float(c.low) for c in candles]
        tr = [max(highs[i] - lows[i],
                  abs(highs[i] - closes[i - 1]),
                  abs(lows[i] - closes[i - 1]))
              for i in range(1, len(candles))]
        current_atr = sum(tr[-14:]) / 14.0
        prior_atr = sum(tr[-28:-14]) / 14.0
        ratio = current_atr / prior_atr if prior_atr > 0 else 0.0
        fast = _ema(closes[-30:], 9)
        slow = _ema(closes[-30:], 21)
        prior_slow = _ema(closes[-35:-5], 21)
        slope = slow - prior_slow
        close = closes[-1]
        prior_high = max(highs[-21:-1])
        prior_low = min(lows[-21:-1])
        prior_range = max(highs[-30:-10]) - min(lows[-30:-10])
        recent_range = max(highs[-10:]) - min(lows[-10:])
        metrics = (current_atr, prior_atr, ratio, fast, slow, prior_slow,
                   slope, close, prior_high, prior_low, prior_range, recent_range)
        if not all(_finite(x) for x in metrics) or current_atr <= 0:
            raise ValueError("Derived regime metrics are invalid.")
        direction = ("BULLISH" if close > fast > slow and slope > 0 else
                     "BEARISH" if close < fast < slow and slope < 0 else "NEUTRAL")
        volatility = ("HIGH" if ratio >= 1.5 else
                      "LOW" if 0 < ratio <= 0.7 else "NORMAL")
        compression = prior_range > 0 and recent_range <= prior_range * 0.55 and ratio <= 0.85
        breakout = close > prior_high or close < prior_low
        transition = breakout or (ratio >= 1.5 and direction != "NEUTRAL")
        separation = abs(fast - slow) / current_atr
        slope_strength = abs(slope) / current_atr
        if compression:
            regime = "COMPRESSION"
        elif transition:
            regime = "TRANSITION"
        elif direction != "NEUTRAL" and separation >= 0.12 and slope_strength >= 0.08:
            regime = "TRENDING_UP" if direction == "BULLISH" else "TRENDING_DOWN"
        elif direction == "NEUTRAL" and separation <= 0.25 and not breakout:
            regime = "RANGING"
        else:
            regime = "MIXED"
        return RegimeResult(
            "READY", timeframe, regime, direction, volatility, compression,
            transition, close, current_atr, ratio, fast, slow, prior_high,
            prior_low, len(candles),
            (f"Direction={direction}; EMA separation={separation:.3f} ATR.",
             f"Volatility={volatility}; current/prior ATR ratio={ratio:.3f}.",
             "Compression compares the latest 10-bar range with the preceding 20-bar range.",
             "Transition marks a close beyond the prior 20-bar range or directional volatility expansion.",
             "Thresholds are research heuristics, not calibrated probabilities."))
    except (ArithmeticError, TypeError, ValueError, OverflowError):
        return RegimeResult(
            "UNAVAILABLE", timeframe, "UNRESOLVED", "UNRESOLVED", "UNRESOLVED",
            False, False, None, None, None, None, None, None, None, len(candles),
            ("Regime metrics could not be computed safely.",))


def classify_multi_timeframe_regime(data: Mapping[str, list[Candle]]) -> MultiTimeframeRegime:
    """Combine explicit timeframe archives; never resample or fill missing bars."""
    if not isinstance(data, Mapping) or not data:
        return MultiTimeframeRegime(
            "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", (),
            ("No timeframe archives supplied.",))
    try:
        results = tuple(classify_market_regime(data[key], key) for key in sorted(data))
    except Exception:
        return MultiTimeframeRegime(
            "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", (),
            ("Timeframe archives could not be inspected safely.",))
    failed = tuple(x for x in results if x.status != "READY")
    if failed:
        return MultiTimeframeRegime(
            "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", results,
            tuple(f"{x.timeframe}: {x.reasons[0]}" for x in failed))
    directions = {x.direction for x in results if x.direction != "NEUTRAL"}
    if len(directions) > 1:
        return MultiTimeframeRegime(
            "READY", "MIXED", "CONFLICT", results,
            ("Timeframes disagree on directional context; consensus is not forced.",))
    regimes = {x.regime for x in results}
    if "COMPRESSION" in regimes:
        overall = "COMPRESSION"
    elif "TRANSITION" in regimes:
        overall = "TRANSITION"
    elif regimes == {"TRENDING_UP"}:
        overall = "TRENDING_UP"
    elif regimes == {"TRENDING_DOWN"}:
        overall = "TRENDING_DOWN"
    elif regimes == {"RANGING"}:
        overall = "RANGING"
    elif len(regimes) == 1:
        overall = next(iter(regimes))
    else:
        overall = "MIXED"
    alignment = next(iter(directions)) if len(directions) == 1 else "NEUTRAL"
    return MultiTimeframeRegime(
        "READY", overall, alignment, results,
        ("Every supplied timeframe archive passed validation.",
         "Alignment is descriptive context only; it does not authorize or block a trade."))
