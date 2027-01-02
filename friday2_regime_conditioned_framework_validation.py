"""Regime-conditioned grading of causal multi-framework alignment.

Market regime is classified only from the closed-candle prefix at each
framework decision timestamp. Later candles are used only by the existing
framework validator's forward labels. Metrics are research diagnostics.
"""
from __future__ import annotations

from collections import defaultdict

from friday2_regime import classify_market_regime
from friday2_framework_validation import validate_framework_alignment


def validate_frameworks_by_regime(candles, snapshots, timeframe, horizon=12,
                                  label_atr_threshold=0.5, min_efficiency=0.35,
                                  max_gap_seconds=None, start_after=None,
                                  end_before=None):
    unavailable = {
        "status": "UNAVAILABLE", "reason": "Regime-conditioned validation unavailable.",
        "groups": [], "summary": {}, "research_only": True,
        "probabilities_available": False, "trade_metrics_available": False,
    }
    if not isinstance(timeframe, str) or not timeframe.strip():
        return {**unavailable, "reason": "A valid timeframe is required."}
    base = validate_framework_alignment(
        candles, snapshots, horizon=horizon,
        label_atr_threshold=label_atr_threshold,
        min_efficiency=min_efficiency,
        max_gap_seconds=max_gap_seconds,
        start_after=start_after, end_before=end_before)
    if base["status"] != "READY":
        return {**unavailable, "status": base["status"],
                "reason": base.get("reason", "Framework validation did not produce samples."),
                "base_validation_status": base["status"]}
    index_for_time = {candle.time: index for index, candle in enumerate(candles)}
    grouped = defaultdict(list)
    skipped_warmup = 0
    for sample in base["samples"]:
        index = index_for_time.get(sample["decision_time"])
        if index is None or index < 59:
            skipped_warmup += 1
            continue
        # The classifier sees exactly the 60 closed candles available at decision.
        regime = classify_market_regime(candles[index - 59:index + 1], timeframe)
        if regime.status != "READY":
            continue
        item = {**sample, "decision_regime": regime.regime,
                "regime_direction": regime.direction,
                "regime_volatility": regime.volatility}
        grouped[regime.regime].append(item)

    groups = []
    for name in sorted(grouped):
        rows = grouped[name]
        aligned = [row for row in rows
                   if row["predicted_direction"] in ("BULLISH", "BEARISH")
                   and row["outcome"] != "INCOMPLETE"]
        matches = sum(row["outcome"] == "DIRECTION_MATCH" for row in aligned)
        mismatches = sum(row["outcome"] == "DIRECTION_MISMATCH" for row in aligned)
        no_follow = sum(row["outcome"] == "NO_DIRECTIONAL_FOLLOW_THROUGH" for row in aligned)
        missed = sum(row["outcome"] == "MISSED_DIRECTIONAL_MOVE" for row in rows)
        groups.append({
            "regime": name,
            "sample_count": len(rows),
            "completed_sample_count": sum(row["outcome"] != "INCOMPLETE" for row in rows),
            "aligned_prediction_count": len(aligned),
            "direction_match_count": matches,
            "direction_mismatch_count": mismatches,
            "no_follow_through_count": no_follow,
            "missed_directional_move_count": missed,
            "directional_accuracy": matches / (matches + mismatches)
                if matches + mismatches else None,
            "false_directional_rate": no_follow / len(aligned) if aligned else None,
            "alignment_coverage": len(aligned) / len(rows) if rows else None,
            "conflicted_count": sum(row["alignment"] in
                ("FRAMEWORK_CONFLICT", "CROSS_FRAMEWORK_DISAGREEMENT") for row in rows),
        })
    if not groups:
        return {**unavailable, "status": "INSUFFICIENT_HISTORY",
                "reason": "No framework samples had a valid 60-candle decision-time regime."}
    return {
        "status": "READY", "timeframe": timeframe, "horizon_bars": horizon,
        "groups": groups,
        "summary": {
            "base_sample_count": base["sample_count"],
            "regime_conditioned_sample_count": sum(group["sample_count"] for group in groups),
            "skipped_regime_warmup_count": skipped_warmup,
            "regime_count": len(groups),
            "directional_predictions": sum(group["aligned_prediction_count"] for group in groups),
            "missed_directional_moves": sum(group["missed_directional_move_count"] for group in groups),
        },
        "methodology": [
            "Regime is classified from the last 60 closed candles at each decision timestamp.",
            "Framework predictions are recomputed and validated by the causal framework validator.",
            "Future candles are used only for forward labels; they never enter decision-time regime classification.",
            "Metrics are stratified by predicted decision-time regime, not future regime.",
            "Overlapping forward-label windows remain dependent; group sample counts are not independent observations.",
            "Directional accuracy excludes neutral labels from its denominator; false directional rate is reported separately.",
            "No probabilities, trade outcomes, execution costs, or PnL are inferred.",
        ],
        "research_only": True, "probabilities_available": False,
        "trade_metrics_available": False,
    }
