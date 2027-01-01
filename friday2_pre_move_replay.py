"""Causal pre-move research replay with strictly separated future labels.

Each decision uses only candles closed at that decision. Subsequent candles are
used only to label what happened afterwards; they never enter the feature
snapshot. This is a diagnostic study, not an executable trading strategy.
"""
from __future__ import annotations

from friday2_pre_move_intelligence import read_pre_move_pressure


def replay_pre_move_intelligence(candles, lookback=12, baseline=24, horizon=12):
    """Evaluate every eligible M5 close and label the following horizon.

    Future labels are close-to-close direction and directional MFE/MAE in
    points. They are deliberately not converted into trade PnL, win rate, or
    expectancy because no entry, stop, target, spread, or fill model exists.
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
                "decision_count": 0, "records": [], "summary": None,
                "research_only": True, "actionable": False}

    records = []
    start = lookback + baseline - 1
    stop = len(candles) - horizon
    for index in range(start, stop):
        prefix = candles[:index + 1]
        reading = read_pre_move_pressure(prefix, lookback=lookback, baseline=baseline)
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
        records.append({
            "decision_time": candles[index].time,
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

    directional = [r for r in records if r["directional_bias_aligned"] is not None]
    aligned_count = sum(r["directional_bias_aligned"] for r in directional)
    summary = {
        "measured_decisions": len(records),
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
            "summary": summary if records else None,
            "research_only": True, "actionable": False}
