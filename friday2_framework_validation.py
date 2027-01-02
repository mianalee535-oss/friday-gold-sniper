"""Walk-forward validation of multi-framework directional alignment.

Snapshots are verified framework-aggregator outputs. Predictions are evaluated
only against later closed candles. Labels are descriptive OHLC heuristics, not
ground truth, probabilities, trade outcomes, or PnL.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math

from friday2_framework_intelligence import aggregate_framework_evidence


def _time(value):
    if not isinstance(value, str) or not value:
        raise ValueError("Timezone-aware timestamp required.")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required.")
    return stamp.astimezone(timezone.utc)


def _finite(value):
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value))


def _valid_archive(candles, max_gap_seconds):
    if not isinstance(candles, list) or len(candles) < 16:
        return False, "At least 16 closed candles are required."
    previous = None
    for index, candle in enumerate(candles):
        try:
            values = (candle.open, candle.high, candle.low, candle.close)
            if any(not _finite(value) or value <= 0 for value in values):
                return False, "Invalid OHLC at candle " + str(index)
            if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close) or candle.low > candle.high:
                return False, "Inconsistent OHLC at candle " + str(index)
            stamp = _time(candle.time)
            if previous is not None:
                gap = (stamp - previous).total_seconds()
                if gap <= 0:
                    return False, "Candles must be strictly chronological."
                if max_gap_seconds is not None and gap > max_gap_seconds:
                    return False, "Candle gap exceeds configured maximum."
            previous = stamp
        except (AttributeError, TypeError, ValueError, OverflowError) as exc:
            return False, str(exc)
    return True, ""


def _baseline_atr(prefix):
    prior = prefix[-15:]
    true_ranges = []
    for index in range(1, len(prior)):
        current, previous = prior[index], prior[index - 1]
        true_ranges.append(max(current.high - current.low,
                               abs(current.high - previous.close),
                               abs(current.low - previous.close)))
    value = sum(true_ranges) / len(true_ranges) if true_ranges else 0.0
    return value if math.isfinite(value) and value > 0 else None


def _forward_label(decision, future, baseline_atr, atr_threshold, min_efficiency):
    closes = [decision.close] + [candle.close for candle in future]
    net = closes[-1] - closes[0]
    path = sum(abs(closes[index] - closes[index - 1])
               for index in range(1, len(closes)))
    efficiency = abs(net) / path if path > 0 else 0.0
    displacement = abs(net) / baseline_atr
    if not all(math.isfinite(value) for value in (net, path, efficiency, displacement)):
        return None
    if displacement >= atr_threshold and efficiency >= min_efficiency:
        direction = "BULLISH" if net > 0 else "BEARISH"
    else:
        direction = "NEUTRAL"
    return direction, displacement, efficiency


def validate_framework_alignment(candles, snapshots, horizon=12,
                                 label_atr_threshold=0.5,
                                 min_efficiency=0.35,
                                 max_gap_seconds=None,
                                 start_after=None, end_before=None):
    """Evaluate aligned framework snapshots against later OHLC-only labels.

    A snapshot must be attached to an exact candle close timestamp. Only
    ALIGNED_BULLISH/ALIGNED_BEARISH are counted as multi-framework predictions;
    single-framework, neutral, conflicted and insufficient states are retained
    as no-direction observations and can expose missed directional moves.
    """
    unavailable = {"status": "UNAVAILABLE", "samples": [], "summary": {},
                   "research_only": True, "probabilities_available": False,
                   "trade_metrics_available": False}
    if (isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1):
        raise ValueError("horizon must be a positive integer.")
    if not _finite(label_atr_threshold) or label_atr_threshold <= 0:
        raise ValueError("label_atr_threshold must be finite and positive.")
    if not _finite(min_efficiency) or not 0 <= min_efficiency <= 1:
        raise ValueError("min_efficiency must be between zero and one.")
    if max_gap_seconds is not None and (not _finite(max_gap_seconds) or max_gap_seconds <= 0):
        raise ValueError("max_gap_seconds must be finite and positive or None.")
    try:
        start = _time(start_after) if start_after is not None else None
        end = _time(end_before) if end_before is not None else None
        if start is not None and end is not None and start >= end:
            raise ValueError("start_after must be earlier than end_before.")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid validation time bounds.") from exc

    valid, reason = _valid_archive(candles, max_gap_seconds)
    if not valid:
        return {**unavailable, "reason": reason}
    if not isinstance(snapshots, list) or len(snapshots) > 100000:
        return {**unavailable, "reason": "Snapshots must be a bounded list."}

    index_for_time = {_time(candle.time): index for index, candle in enumerate(candles)}
    clean_snapshots = []
    seen = set()
    for raw in snapshots:
        if (not isinstance(raw, dict) or raw.get("status") != "READY"
                or raw.get("research_only") is not True or raw.get("actionable") is not False
                or not isinstance(raw.get("observations"), list)):
            return {**unavailable, "reason": "Snapshot is not a valid research-only framework report."}
        try:
            stamp = _time(raw.get("as_of"))
        except (TypeError, ValueError, OverflowError) as exc:
            return {**unavailable, "reason": str(exc)}
        if stamp not in index_for_time or stamp in seen:
            return {**unavailable, "reason": "Snapshots must map uniquely to exact candle closes."}
        threshold_values = [item.get("stale_after_seconds") for item in raw["observations"]
                            if isinstance(item, dict)]
        if any(not _finite(value) or value <= 0 for value in threshold_values):
            return {**unavailable, "reason": "Snapshot staleness threshold is invalid."}
        thresholds = set(threshold_values)
        if len(thresholds) > 1:
            return {**unavailable, "reason": "Snapshot contains inconsistent staleness thresholds."}
        stale_after = next(iter(thresholds), 1800)
        rebuilt = aggregate_framework_evidence(raw["observations"], raw["as_of"], stale_after_seconds=stale_after)
        if (rebuilt["status"] != "READY"
                or isinstance(raw.get("framework_count"), bool)
                or not isinstance(raw.get("framework_count"), int)
                or isinstance(raw.get("directional_framework_count"), bool)
                or not isinstance(raw.get("directional_framework_count"), int)
                or raw.get("alignment") != rebuilt["alignment"]
                or raw.get("direction") != rebuilt["direction"]
                or raw.get("framework_count") != rebuilt["framework_count"]
                or raw.get("directional_framework_count") != rebuilt["directional_framework_count"]):
            return {**unavailable, "reason": "Snapshot summary does not match its provenance-tagged observations."}
        seen.add(stamp)
        clean_snapshots.append((stamp, index_for_time[stamp], rebuilt))

    if any(right[1] <= left[1] for left, right in zip(clean_snapshots, clean_snapshots[1:])):
        return {**unavailable, "reason": "Framework snapshots must be strictly chronological."}

    samples = []
    for stamp, index, snapshot in clean_snapshots:
        if index < 15 or (start is not None and stamp < start) or (end is not None and stamp >= end):
            continue
        future = candles[index + 1:index + 1 + horizon]
        predicted = (snapshot["direction"] if snapshot["alignment"] in
                     ("ALIGNED_BULLISH", "ALIGNED_BEARISH") else "UNRESOLVED")
        if len(future) < horizon:
            samples.append({
                "decision_time": candles[index].time, "label_start_time": None,
                "label_end_time": None, "alignment": snapshot["alignment"],
                "predicted_direction": predicted, "forward_direction_label": "INCOMPLETE",
                "outcome": "INCOMPLETE", "mfe_points": None, "mae_points": None,
                "bars_observed": len(future), "horizon_bars": horizon,
            })
            continue
        baseline = _baseline_atr(candles[:index + 1])
        if baseline is None:
            continue
        forward = _forward_label(
            candles[index], future, baseline, label_atr_threshold, min_efficiency)
        if forward is None:
            continue
        label, displacement, efficiency = forward
        if predicted == "UNRESOLVED":
            outcome = "MISSED_DIRECTIONAL_MOVE" if label in ("BULLISH", "BEARISH") else "NO_DIRECTIONAL_PREDICTION"
            mfe = mae = None
        elif predicted == label:
            outcome = "DIRECTION_MATCH"
            mfe = max(0.0, max(c.high for c in future) - candles[index].close) if predicted == "BULLISH" else max(0.0, candles[index].close - min(c.low for c in future))
            mae = max(0.0, candles[index].close - min(c.low for c in future)) if predicted == "BULLISH" else max(0.0, max(c.high for c in future) - candles[index].close)
        elif label == "NEUTRAL":
            outcome = "NO_DIRECTIONAL_FOLLOW_THROUGH"
            mfe = max(0.0, max(c.high for c in future) - candles[index].close) if predicted == "BULLISH" else max(0.0, candles[index].close - min(c.low for c in future))
            mae = max(0.0, candles[index].close - min(c.low for c in future)) if predicted == "BULLISH" else max(0.0, max(c.high for c in future) - candles[index].close)
        else:
            outcome = "DIRECTION_MISMATCH"
            mfe = max(0.0, max(c.high for c in future) - candles[index].close) if predicted == "BULLISH" else max(0.0, candles[index].close - min(c.low for c in future))
            mae = max(0.0, candles[index].close - min(c.low for c in future)) if predicted == "BULLISH" else max(0.0, max(c.high for c in future) - candles[index].close)
        if mfe is not None and (not _finite(mfe) or not _finite(mae)):
            continue
        samples.append({
            "decision_time": candles[index].time,
            "label_start_time": future[0].time, "label_end_time": future[-1].time,
            "alignment": snapshot["alignment"], "predicted_direction": predicted,
            "forward_direction_label": label, "outcome": outcome,
            "mfe_points": round(mfe, 5) if mfe is not None else None,
            "mae_points": round(mae, 5) if mae is not None else None,
            "forward_displacement_atr": round(displacement, 5),
            "forward_efficiency": round(efficiency, 5),
            "bars_observed": horizon, "horizon_bars": horizon,
        })

    if not samples:
        return {**unavailable, "status": "INSUFFICIENT_HISTORY",
                "reason": "No complete or incomplete snapshots fall inside the validation window."}

    complete_samples = [item for item in samples if item["outcome"] != "INCOMPLETE"]
    aligned = [item for item in complete_samples
               if item["predicted_direction"] in ("BULLISH", "BEARISH")]
    matches = sum(item["outcome"] == "DIRECTION_MATCH" for item in aligned)
    mismatches = sum(item["outcome"] == "DIRECTION_MISMATCH" for item in aligned)
    no_follow = sum(item["outcome"] == "NO_DIRECTIONAL_FOLLOW_THROUGH" for item in aligned)
    misses = sum(item["outcome"] == "MISSED_DIRECTIONAL_MOVE" for item in samples)
    directional_labels = sum(item["forward_direction_label"] in ("BULLISH", "BEARISH")
                             for item in samples)
    decisions = [index_for_time[_time(item["decision_time"])] for item in samples]
    clusters = []
    current = []
    previous = None
    for index in decisions:
        if current and index - previous >= horizon:
            clusters.append(current)
            current = []
        current.append(index)
        previous = index
    if current:
        clusters.append(current)
    outcome_counts = {}
    for item in samples:
        outcome_counts[item["outcome"]] = outcome_counts.get(item["outcome"], 0) + 1

    return {
        "status": "READY", "sample_count": len(samples), "horizon_bars": horizon,
        "label_atr_threshold": label_atr_threshold, "min_efficiency": min_efficiency,
        "summary": {
            "completed_sample_count": len(complete_samples),
            "aligned_prediction_count": len(aligned),
            "direction_match_count": matches,
            "direction_mismatch_count": mismatches,
            "no_directional_follow_through_count": no_follow,
            "directional_accuracy": matches / (matches + mismatches) if matches + mismatches else None,
            "false_directional_rate": no_follow / len(aligned) if aligned else None,
            "directional_label_count": directional_labels,
            "alignment_coverage": len(aligned) / len(complete_samples) if complete_samples else None,
            "missed_directional_move_count": misses,
            "single_framework_count": sum(item["alignment"] == "SINGLE_FRAMEWORK" for item in samples),
            "conflicted_count": sum(item["alignment"] in
                                    ("FRAMEWORK_CONFLICT", "CROSS_FRAMEWORK_DISAGREEMENT")
                                    for item in samples),
            "incomplete_count": outcome_counts.get("INCOMPLETE", 0),
            "outcome_counts": outcome_counts,
            "mean_mfe_points": (sum(item["mfe_points"] for item in aligned if item["mfe_points"] is not None)
                                / sum(item["mfe_points"] is not None for item in aligned)
                                if any(item["mfe_points"] is not None for item in aligned) else None),
            "mean_mae_points": (sum(item["mae_points"] for item in aligned if item["mae_points"] is not None)
                                / sum(item["mae_points"] is not None for item in aligned)
                                if any(item["mae_points"] is not None for item in aligned) else None),
        },
        "overlap_diagnostics": {
            "cluster_count": len(clusters),
            "max_samples_in_cluster": max((len(cluster) for cluster in clusters), default=0),
            "clusters_are_independent": False,
            "definition": "Forward-label windows overlap when decision indices differ by less than horizon.",
        },
        "samples": samples,
        "methodology": [
            "Each framework snapshot is recomputed from its provenance-tagged observations before grading.",
            "Snapshot timestamps must match an exact closed-candle timestamp.",
            "Future labels use only later candles; they never enter the snapshot or its validation.",
            "Forward direction requires net displacement >= configured prior-ATR threshold and minimum path efficiency.",
            "Only multi-framework ALIGNED_BULLISH/ALIGNED_BEARISH states count as directional predictions.",
            "Single-framework, neutral, conflicted and insufficient states are retained and can expose missed moves.",
            "MFE/MAE are directional price excursions from the decision close, not trade results.",
            "Overlapping forward windows are dependent; no probabilities or PnL are inferred.",
        ],
        "research_only": True, "probabilities_available": False,
        "trade_metrics_available": False,
    }
