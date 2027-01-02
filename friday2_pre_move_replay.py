"""Causal, timeframe-agnostic pre-move research replay.

Each decision uses only the trailing closed-candle feature window available at
that close. Subsequent candles are isolated as future outcome labels. Monthly
summaries are keyed by decision month; no month is pooled into another.
"""
from __future__ import annotations

from datetime import datetime
from statistics import mean

from friday2_pre_move_intelligence import read_pre_move_pressure


def _stamp(value):
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware candle timestamps required")
    return stamp


def _validate_candles(candles):
    previous = None
    for index, candle in enumerate(candles):
        values = (candle.open, candle.high, candle.low, candle.close)
        if any(isinstance(x, bool) or not isinstance(x, (int, float))
               or x <= 0 or x != x or abs(x) == float("inf") for x in values):
            raise ValueError("invalid OHLC values at index " + str(index))
        if (candle.low > min(candle.open, candle.close)
                or candle.high < max(candle.open, candle.close)
                or candle.low > candle.high):
            raise ValueError("inconsistent OHLC values at index " + str(index))
        stamp = _stamp(candle.time)
        if previous is not None and stamp <= previous:
            raise ValueError("candles must be strictly chronological")
        previous = stamp


def _month_summary(rows, horizon):
    directional = [r for r in rows if r["directional_bias_aligned"] is not None]
    aligned = sum(r["directional_bias_aligned"] for r in directional)
    return {
        "decision_count": len(rows),
        "directional_bias_decisions": len(directional),
        "balanced_decisions": len(rows) - len(directional),
        "directionally_aligned": aligned,
        "directional_alignment_rate": round(aligned / len(directional), 4)
            if directional else None,
        "up_labels": sum(r["future_direction"] == "UP" for r in rows),
        "down_labels": sum(r["future_direction"] == "DOWN" for r in rows),
        "flat_labels": sum(r["future_direction"] == "FLAT" for r in rows),
        "mean_bullish_mfe_points": round(mean(r["bullish_mfe_points"] for r in rows), 5)
            if rows else None,
        "mean_bullish_mae_points": round(mean(r["bullish_mae_points"] for r in rows), 5)
            if rows else None,
        "mean_bearish_mfe_points": round(mean(r["bearish_mfe_points"] for r in rows), 5)
            if rows else None,
        "mean_bearish_mae_points": round(mean(r["bearish_mae_points"] for r in rows), 5)
            if rows else None,
        "horizon_candles": horizon,
        "grouping": "decision_month; future horizon may cross month boundary",
    }


def replay_pre_move_intelligence(candles, lookback=12, baseline=24, horizon=12):
    """Replay every eligible closed candle, including M15 data.

    Candles must be oldest-first and timezone-aware. Future labels are
    close-to-close direction and directional MFE/MAE in price points. They
    are not trade PnL, win rate, or expectancy: no entry/fill/exit/cost model
    is implied. Feature validation is linear once; each decision passes only
    its trailing lookback+baseline window to the pressure reader.
    """
    for name, value in (("lookback", lookback), ("baseline", baseline),
                        ("horizon", horizon)):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(name + " must be a positive integer")
    if lookback < 4 or baseline < 4:
        raise ValueError("lookback and baseline must be >= 4")
    if not isinstance(candles, list):
        raise ValueError("candles must be a list")
    if len(candles) < lookback + baseline + horizon:
        return {"status": "UNAVAILABLE", "reason": "Insufficient history and forward horizon",
                "decision_count": 0, "records": [], "monthly": {}, "summary": None,
                "research_only": True, "actionable": False}

    _validate_candles(candles)
    records = []
    start = lookback + baseline - 1
    stop = len(candles) - horizon
    feature_size = lookback + baseline
    for index in range(start, stop):
        # Reader uses only this trailing window; no future candle is included.
        # This avoids repeatedly rescanning all historical candles.
        feature_window = candles[index + 1 - feature_size:index + 1]
        reading = read_pre_move_pressure(
            feature_window, lookback=lookback, baseline=baseline)
        if reading.get("status") != "MEASURED":
            continue
        entry_reference = candles[index].close
        future = candles[index + 1:index + 1 + horizon]
        final_change = future[-1].close - entry_reference
        future_high = max(c.high for c in future)
        future_low = min(c.low for c in future)
        bullish_mfe = max(0.0, future_high - entry_reference)
        bullish_mae = max(0.0, entry_reference - future_low)
        bearish_mfe = max(0.0, entry_reference - future_low)
        bearish_mae = max(0.0, future_high - entry_reference)
        realised_direction = ("UP" if final_change > 0 else
                              "DOWN" if final_change < 0 else "FLAT")
        bias = reading["bias"]
        aligned = ((bias == "BULLISH_PRESSURE" and realised_direction == "UP") or
                   (bias == "BEARISH_PRESSURE" and realised_direction == "DOWN"))
        decision_stamp = _stamp(candles[index].time)
        future_stamp = _stamp(future[-1].time)
        records.append({
            "decision_time": candles[index].time,
            "decision_month": decision_stamp.strftime("%Y-%m"),
            "label_end_time": future[-1].time,
            "label_end_month": future_stamp.strftime("%Y-%m"),
            "decision_index": index,
            "bias": bias,
            "state": reading["state"],
            "bullish_evidence_score": reading["bullish_evidence_score"],
            "bearish_evidence_score": reading["bearish_evidence_score"],
            "compression_ratio": reading["compression_ratio"],
            "forward_horizon_candles": horizon,
            "future_direction": realised_direction,
            "future_close_change_points": round(final_change, 5),
            "bullish_mfe_points": round(bullish_mfe, 5),
            "bullish_mae_points": round(bullish_mae, 5),
            "bearish_mfe_points": round(bearish_mfe, 5),
            "bearish_mae_points": round(bearish_mae, 5),
            "directional_bias_aligned": aligned if bias != "BALANCED" else None,
            "label_is_future_only": True,
            "research_only": True,
        })

    monthly_rows = {}
    for record in records:
        monthly_rows.setdefault(record["decision_month"], []).append(record)
    monthly = {month: _month_summary(rows, horizon)
               for month, rows in sorted(monthly_rows.items())}
    directional = [r for r in records if r["directional_bias_aligned"] is not None]
    aligned_count = sum(r["directional_bias_aligned"] for r in directional)
    summary = {
        "measured_decisions": len(records),
        "months_with_decisions": len(monthly),
        "directional_bias_decisions": len(directional),
        "balanced_decisions": len(records) - len(directional),
        "directionally_aligned": aligned_count,
        "directional_alignment_rate": round(aligned_count / len(directional), 4)
            if directional else None,
        "up_labels": sum(r["future_direction"] == "UP" for r in records),
        "down_labels": sum(r["future_direction"] == "DOWN" for r in records),
        "flat_labels": sum(r["future_direction"] == "FLAT" for r in records),
        "horizon_candles": horizon,
        "interpretation": (
            "Descriptive directional diagnostic only; overlapping horizons, "
            "no executable entries, no costs, and no trade-performance claim."
        ),
    }
    return {"status": "MEASURED" if records else "UNAVAILABLE",
            "decision_count": len(records), "records": records,
            "monthly": monthly, "summary": summary if records else None,
            "timeframe_agnostic": True, "research_only": True, "actionable": False}
