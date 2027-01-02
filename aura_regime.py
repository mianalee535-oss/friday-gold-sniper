"""Causal market-regime classification for AURA research.

Consumes ordered, closed OHLC candles only. No feed, resampling, forecast,
probability, trade signal, or execution instruction is produced.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping, Sequence


@dataclass(frozen=True)
class RegimeSnapshot:
    timeframe: str
    state: str
    regime: str
    direction: str
    volatility: str
    compression: bool
    transition: bool
    close: float
    atr: float
    atr_ratio: float
    ema_fast: float
    ema_slow: float
    range_high: float
    range_low: float
    bars_used: int
    reasons: tuple[str, ...]
    research_only: bool = True


@dataclass(frozen=True)
class MultiTimeframeRegime:
    state: str
    regime: str
    alignment: str
    snapshots: tuple[RegimeSnapshot, ...]
    reasons: tuple[str, ...]
    research_only: bool = True


def _finite(value) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_history(bars: Sequence[Mapping]) -> bool:
    if not isinstance(bars, (list, tuple)) or len(bars) < 60:
        return False
    previous = None
    for bar in bars:
        if not isinstance(bar, Mapping):
            return False
        try:
            values = tuple(bar.get(key) for key in ("open", "high", "low", "close"))
            stamp = bar.get("close_time")
        except Exception:
            return False
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not _finite(v)
               for v in values):
            return False
        o, h, l, c = values
        if l > min(o, c) or h < max(o, c) or l > h:
            return False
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


def _ema(values: list[float], period: int) -> float:
    alpha = 2.0 / (period + 1.0)
    result = values[0]
    for value in values[1:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def classify_regime(bars: Sequence[Mapping], timeframe: str) -> RegimeSnapshot:
    """Classify one timeframe. Returns UNAVAILABLE for any unsafe input."""
    if not isinstance(timeframe, str) or not timeframe.strip() or not _valid_history(bars):
        return RegimeSnapshot(
            str(timeframe) if isinstance(timeframe, str) else None,
            "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", "UNRESOLVED",
            False, False, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0,
            ("At least 60 valid, ordered, timezone-aware closed candles are required.",))
    try:
        closes = [float(row["close"]) for row in bars]
        highs = [float(row["high"]) for row in bars]
        lows = [float(row["low"]) for row in bars]
        tr = [max(highs[i] - lows[i],
                  abs(highs[i] - closes[i - 1]),
                  abs(lows[i] - closes[i - 1]))
              for i in range(1, len(bars))]
        atr = sum(tr[-14:]) / 14.0
        prior_atr = sum(tr[-28:-14]) / 14.0
        atr_ratio = atr / prior_atr if prior_atr > 0 else 0.0
        fast = _ema(closes[-30:], 9)
        slow = _ema(closes[-30:], 21)
        earlier_slow = _ema(closes[-35:-5], 21)
        slope = slow - earlier_slow
        close = closes[-1]
        prior_high = max(highs[-21:-1])
        prior_low = min(lows[-21:-1])
        recent_high = max(highs[-10:])
        recent_low = min(lows[-10:])
        prior_range = max(highs[-30:-10]) - min(lows[-30:-10])
        recent_range = recent_high - recent_low
        values = (atr, prior_atr, atr_ratio, fast, slow, earlier_slow, slope,
                  close, prior_high, prior_low, recent_range, prior_range)
        if not all(_finite(x) for x in values) or atr <= 0:
            raise ValueError("Derived metrics are not finite or ATR is zero.")

        direction = ("BULLISH" if close > fast > slow and slope > 0 else
                     "BEARISH" if close < fast < slow and slope < 0 else "NEUTRAL")
        volatility = ("HIGH" if atr_ratio >= 1.5 else
                      "LOW" if 0 < atr_ratio <= 0.7 else "NORMAL")
        compression = (prior_range > 0 and recent_range <= prior_range * 0.55
                       and atr_ratio <= 0.85)
        breakout = close > prior_high or close < prior_low
        expansion = atr_ratio >= 1.5
        transition = breakout or (expansion and direction != "NEUTRAL")
        ema_separation = abs(fast - slow) / atr
        slope_strength = abs(slope) / atr
        if compression:
            regime = "COMPRESSION"
        elif transition:
            regime = "TRANSITION"
        elif direction != "NEUTRAL" and ema_separation >= 0.12 and slope_strength >= 0.08:
            regime = "TRENDING_UP" if direction == "BULLISH" else "TRENDING_DOWN"
        elif direction == "NEUTRAL" and ema_separation <= 0.25 and not breakout:
            regime = "RANGING"
        else:
            regime = "MIXED"

        reasons = (
            f"Direction={direction}; EMA separation={ema_separation:.3f} ATR.",
            f"Volatility={volatility}; current/prior ATR ratio={atr_ratio:.3f}.",
            "Compression uses recent 10-bar range versus preceding 20-bar range.",
            "Transition marks a close beyond the prior 20-bar range or directional volatility expansion.",
            "Thresholds are deterministic research heuristics, not calibrated probabilities.",
        )
        return RegimeSnapshot(
            timeframe, "VERIFIED", regime, direction, volatility, compression,
            transition, close, atr, atr_ratio, fast, slow, prior_high, prior_low,
            len(bars), reasons)
    except (ArithmeticError, TypeError, ValueError, OverflowError):
        return RegimeSnapshot(
            timeframe, "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", "UNRESOLVED",
            False, False, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, len(bars),
            ("Regime metrics could not be computed safely.",))


def classify_multi_timeframe(data: Mapping[str, Sequence[Mapping]]) -> MultiTimeframeRegime:
    """Combine explicitly supplied archives; never resample or fill missing bars."""
    if not isinstance(data, Mapping) or not data:
        return MultiTimeframeRegime(
            "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", (),
            ("No timeframe archives supplied.",))
    try:
        snapshots = tuple(classify_regime(data[key], key) for key in sorted(data))
    except Exception:
        return MultiTimeframeRegime(
            "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", (),
            ("Timeframe archives could not be inspected safely.",))
    unavailable = tuple(x for x in snapshots if x.state != "VERIFIED")
    if unavailable:
        return MultiTimeframeRegime(
            "UNAVAILABLE", "UNRESOLVED", "UNRESOLVED", snapshots,
            tuple(f"{x.timeframe}: {x.reasons[0]}" for x in unavailable))
    directional = {x.direction for x in snapshots if x.direction != "NEUTRAL"}
    if len(directional) > 1:
        return MultiTimeframeRegime(
            "VERIFIED", "MIXED", "CONFLICT", snapshots,
            ("Verified timeframes disagree on directional context; no consensus forced.",))
    regimes = {x.regime for x in snapshots}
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
    alignment = next(iter(directional)) if len(directional) == 1 else "NEUTRAL"
    return MultiTimeframeRegime(
        "VERIFIED", overall, alignment, snapshots,
        ("All supplied timeframe archives passed independent validation.",
         "Timeframe agreement is descriptive only; it is not a trade signal."))
