"""Causal pre-move market-state diagnostics for F.R.I.D.A.Y. 2.0.

Measures observable compression and directional candle pressure. It does not
claim order-flow, institutional positioning, or calibrated probabilities.
"""
from __future__ import annotations
from datetime import datetime

def _stamp(value):
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware candle timestamps required")
    return stamp

def read_pre_move_pressure(candles, lookback=12, baseline=24):
    """Return two-sided descriptive evidence from supplied closed M5 candles."""
    if (not isinstance(lookback, int) or isinstance(lookback, bool)
            or not isinstance(baseline, int) or isinstance(baseline, bool)
            or lookback < 4 or baseline < 4):
        raise ValueError("lookback and baseline must be integers >= 4")
    if not isinstance(candles, list) or len(candles) < lookback + baseline:
        return {"status": "UNAVAILABLE", "reason": "Insufficient closed candles",
                "bullish": None, "bearish": None}
    previous = None
    for candle in candles:
        values = (candle.open, candle.high, candle.low, candle.close)
        if any(isinstance(x, bool) or not isinstance(x, (int, float))
               or x <= 0 or x != x or abs(x) == float("inf") for x in values):
            return {"status": "UNAVAILABLE", "reason": "Invalid OHLC values",
                    "bullish": None, "bearish": None}
        if candle.low > min(candle.open, candle.close) or candle.high < max(
                candle.open, candle.close) or candle.low > candle.high:
            return {"status": "UNAVAILABLE", "reason": "Inconsistent OHLC values",
                    "bullish": None, "bearish": None}
        stamp = _stamp(candle.time)
        if previous is not None and stamp <= previous:
            return {"status": "UNAVAILABLE", "reason": "Candles not chronological",
                    "bullish": None, "bearish": None}
        previous = stamp
    recent = candles[-lookback:]
    prior = candles[-lookback-baseline:-lookback]
    def avg_range(rows):
        return sum(c.high - c.low for c in rows) / len(rows)
    base_range, recent_range = avg_range(prior), avg_range(recent)
    if base_range <= 0:
        return {"status": "UNAVAILABLE", "reason": "Zero baseline range",
                "bullish": None, "bearish": None}
    compression = recent_range / base_range
    total_range = sum(max(c.high - c.low, 1e-12) for c in recent)
    signed_body = sum(c.close - c.open for c in recent) / total_range
    close_location = sum(
        (2 * c.close - c.high - c.low) / max(c.high - c.low, 1e-12)
        for c in recent
    ) / lookback
    prior_high, prior_low = max(c.high for c in prior), min(c.low for c in prior)
    failed_up = sum(c.high > prior_high and c.close <= prior_high for c in recent)
    failed_down = sum(c.low < prior_low and c.close >= prior_low for c in recent)
    bull_raw = max(0.0, signed_body) * 0.55 + max(0.0, close_location) * 0.35 + min(failed_down, 2) * 0.05
    bear_raw = max(0.0, -signed_body) * 0.55 + max(0.0, -close_location) * 0.35 + min(failed_up, 2) * 0.05
    scale = max(bull_raw + bear_raw, 1e-12)
    bullish, bearish = round(100 * bull_raw / scale, 1), round(100 * bear_raw / scale, 1)
    state = "COMPRESSION" if compression <= 0.75 else "EXPANSION" if compression >= 1.25 else "BALANCED"
    bias = "BALANCED" if abs(bullish - bearish) < 12 else (
        "BULLISH_PRESSURE" if bullish > bearish else "BEARISH_PRESSURE")
    return {
        "status": "MEASURED", "state": state, "bias": bias,
        "compression_ratio": round(compression, 4),
        "bullish_evidence_score": bullish, "bearish_evidence_score": bearish,
        "signed_body_pressure": round(signed_body, 4),
        "close_location_pressure": round(close_location, 4),
        "failed_up_excursions": failed_up, "failed_down_excursions": failed_down,
        "lookback_candles": lookback, "baseline_candles": baseline,
        "interpretation_limit": "Descriptive OHLC evidence only; not a probability, order-flow measurement, forecast guarantee, or trade permission.",
        "research_only": True, "actionable": False,
    }
