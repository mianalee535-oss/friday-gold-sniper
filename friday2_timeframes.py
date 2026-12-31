"""Higher-timeframe context helpers; informational only, not a trade filter."""
from __future__ import annotations

from friday2_core import Candle, atr, ema, structure_snapshot


def build_h4_context(candles: list[Candle]) -> dict:
    """Summarize closed H4 trend/structure without overriding the entry engine.

    H4 bias is deliberately informational until walk-forward validation proves
    that using it as a hard gate improves out-of-sample results.
    """
    if not isinstance(candles, list) or any(not isinstance(c, Candle) for c in candles):
        return {"status": "UNAVAILABLE", "bias": "UNKNOWN",
                "reason": "H4 candles must be a list of validated Candle objects"}
    if len(candles) < 21:
        return {"status": "UNAVAILABLE", "bias": "UNKNOWN",
                "reason": f"Only {len(candles)} closed H4 candles; 21 required"}
    closes = [c.close for c in candles]
    current_ema = ema(closes, 20)
    previous_ema = ema(closes[:-1], 20)
    volatility = atr(candles)
    if current_ema is None or previous_ema is None or volatility is None:
        return {"status": "UNAVAILABLE", "bias": "UNKNOWN",
                "reason": "H4 EMA/ATR calculation is not ready"}
    slope = current_ema - previous_ema
    last_close = closes[-1]
    if last_close > current_ema and slope > 0:
        bias = "BULLISH"
    elif last_close < current_ema and slope < 0:
        bias = "BEARISH"
    else:
        bias = "NEUTRAL"
    structure = structure_snapshot(candles, "H4", volatility, include_details=False)
    return {
        "status": "READY",
        "bias": bias,
        "last_closed_candle": candles[-1].time,
        "last_close": round(last_close, 2),
        "ema20": round(current_ema, 4),
        "ema20_slope": round(slope, 5),
        "atr14": round(volatility, 3),
        "swing_highs": structure["swing_highs"],
        "swing_lows": structure["swing_lows"],
        "note": "Context only; H4 bias does not block or authorize a trade.",
    }
