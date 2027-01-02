"""Walk-forward stability audit for adaptive evidence-weight snapshots.

This module measures historical weight drift only. It does not decide that a
framework is predictive, and it never labels weights stable unless the caller
supplies an explicit maximum-drift tolerance.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math


def _timestamp(value):
    if not isinstance(value, str) or not value:
        raise ValueError("Timezone-aware timestamp required.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required.")
    return parsed.astimezone(timezone.utc)


def audit_adaptive_weight_stability(snapshots, min_snapshots=3,
                                    max_abs_weight_drift=None):
    unavailable = {
        "status": "UNAVAILABLE", "reason": "Weight stability cannot be assessed.",
        "snapshot_count": 0, "comparisons": [], "research_only": True,
        "actionable": False, "probabilities_available": False,
    }
    if not isinstance(snapshots, list):
        return {**unavailable, "reason": "Snapshots must be a list."}
    if (isinstance(min_snapshots, bool) or not isinstance(min_snapshots, int)
            or min_snapshots < 3 or min_snapshots > 10000):
        return {**unavailable, "reason": "min_snapshots must be an integer from 3 to 10000."}
    if max_abs_weight_drift is not None and (
            isinstance(max_abs_weight_drift, bool)
            or not isinstance(max_abs_weight_drift, (int, float))
            or not math.isfinite(max_abs_weight_drift)
            or not 0 <= max_abs_weight_drift <= 1):
        return {**unavailable, "reason": "max_abs_weight_drift must be between 0 and 1 or None."}
    if len(snapshots) < min_snapshots:
        return {**unavailable, "status": "INSUFFICIENT_HISTORY",
                "reason": "Not enough chronological weight snapshots for a stability audit."}

    parsed = []
    regime = None
    group_ids = None
    for snapshot in snapshots:
        if not isinstance(snapshot, dict) or snapshot.get("status") != "READY":
            return {**unavailable, "reason": "Every snapshot must be a READY adaptive-weight report."}
        if snapshot.get("research_only") is not True or snapshot.get("actionable") is not False:
            return {**unavailable, "reason": "Snapshots must be explicitly research-only and non-actionable."}
        if snapshot.get("probabilities_available") is not False:
            return {**unavailable, "reason": "Weight snapshots cannot claim probability availability."}
        try:
            stamp = _timestamp(snapshot.get("as_of"))
        except (TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Every snapshot requires a timezone-aware as_of."}
        current_regime = snapshot.get("regime")
        weights = snapshot.get("weights")
        if not isinstance(current_regime, str) or not isinstance(weights, list) or not weights:
            return {**unavailable, "reason": "Snapshot regime and weights are required."}
        if regime is None:
            regime = current_regime
        elif regime != current_regime:
            return {**unavailable, "reason": "Snapshots from different regimes cannot be compared."}
        values = {}
        for item in weights:
            if not isinstance(item, dict):
                return {**unavailable, "reason": "Malformed weight entry."}
            group_id = item.get("source_group_id")
            weight = item.get("weight")
            if (isinstance(group_id, bool) or not isinstance(group_id, int)
                    or isinstance(weight, bool) or not isinstance(weight, (int, float))
                    or not math.isfinite(weight) or not 0 < weight <= 1
                    or group_id in values):
                return {**unavailable, "reason": "Invalid or duplicate source-group weight."}
            values[group_id] = float(weight)
        if abs(sum(values.values()) - 1.0) > 0.00001:
            return {**unavailable, "reason": "Each snapshot must have normalized weights."}
        current_ids = set(values)
        if group_ids is None:
            group_ids = current_ids
        elif group_ids != current_ids:
            return {**unavailable, "reason": "Source-group membership changed; comparable drift is unavailable."}
        parsed.append((stamp, values, snapshot.get("sample_count")))
    if any(parsed[i][0] >= parsed[i + 1][0] for i in range(len(parsed) - 1)):
        return {**unavailable, "reason": "Snapshots must be strictly chronological with unique as_of values."}
    if any(isinstance(count, bool) or not isinstance(count, int) or count < 1
           for _, _, count in parsed):
        return {**unavailable, "reason": "Every snapshot requires a positive sample_count."}

    comparisons = []
    all_drifts = []
    for left, right in zip(parsed, parsed[1:]):
        deltas = {group_id: round(right[1][group_id] - left[1][group_id], 8)
                  for group_id in sorted(group_ids)}
        max_drift = max(abs(value) for value in deltas.values())
        mean_drift = sum(abs(value) for value in deltas.values()) / len(deltas)
        top_before = max(left[1], key=left[1].get)
        top_after = max(right[1], key=right[1].get)
        comparisons.append({
            "from_as_of": left[0].isoformat(), "to_as_of": right[0].isoformat(),
            "from_sample_count": left[2], "to_sample_count": right[2],
            "max_abs_weight_drift": round(max_drift, 8),
            "mean_abs_weight_drift": round(mean_drift, 8),
            "top_source_group_changed": top_before != top_after,
            "group_weight_deltas": deltas,
        })
        all_drifts.append(max_drift)
    observed_max = max(all_drifts, default=0.0)
    assessment = "NOT_ASSESSED"
    if max_abs_weight_drift is not None:
        assessment = ("WITHIN_CALLER_TOLERANCE" if observed_max <= max_abs_weight_drift
                      else "EXCEEDS_CALLER_TOLERANCE")
    return {
        "status": "MEASURED", "regime": regime, "snapshot_count": len(parsed),
        "comparison_count": len(comparisons), "max_abs_weight_drift": round(observed_max, 8),
        "mean_pairwise_max_abs_weight_drift": round(sum(all_drifts) / len(all_drifts), 8),
        "top_source_group_changed_count": sum(
            item["top_source_group_changed"] for item in comparisons),
        "caller_tolerance": max_abs_weight_drift, "tolerance_assessment": assessment,
        "comparisons": comparisons,
        "methodology": [
            "Only READY research-only adaptive-weight snapshots are compared.",
            "All snapshots must share one regime and exactly the same source-group membership.",
            "Snapshots must be strictly chronological and carry positive sample counts.",
            "Drift is the absolute change in normalized source-group weight between consecutive snapshots.",
            "No stability verdict is issued unless the caller supplies an explicit drift tolerance.",
            "Measured stability is not evidence of predictive accuracy or profitability.",
        ],
        "research_only": True, "actionable": False, "probabilities_available": False,
    }
