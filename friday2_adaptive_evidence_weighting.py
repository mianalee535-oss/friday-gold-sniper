"""Causally gated, source-group adaptive evidence weighting.

Weights are derived only from caller-attested, completed historical outcomes.
The module does not train on aggregate framework alignment because that cannot
attribute outcomes to individual frameworks. Shared-source frameworks receive
one group-level weight, preventing duplicated labels from multiplying evidence.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import math


_ALLOWED_REGIMES = {
    "TRENDING_UP", "TRENDING_DOWN", "RANGING", "MIXED", "TRANSITION", "COMPRESSION"
}
_ALLOWED_OUTCOMES = {"DIRECTION_MATCH", "DIRECTION_MISMATCH",
                     "NO_DIRECTIONAL_FOLLOW_THROUGH"}


def _timestamp(value):
    if not isinstance(value, str) or not value:
        raise ValueError("Timezone-aware timestamp required.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required.")
    return parsed.astimezone(timezone.utc)


def derive_adaptive_evidence_weights(history, source_audit, as_of,
                                     regime, min_samples=20,
                                     prior_strength=1.0):
    """Return regime-specific source-group weights or an explicit unavailable state.

    history rows require framework, decision_time, label_end_time, regime,
    outcome and independent_block_id. The block ID is caller-attested and
    collapses overlapping/related labels to one group-level observation.
    """
    unavailable = {
        "status": "UNAVAILABLE", "reason": "Adaptive evidence weights unavailable.",
        "regime": regime if isinstance(regime, str) else "UNRESOLVED",
        "weights": [], "sample_count": 0, "research_only": True,
        "actionable": False, "probabilities_available": False,
    }
    if not isinstance(history, list) or not isinstance(source_audit, dict):
        return {**unavailable, "reason": "Historical evidence and source audit are required."}
    if source_audit.get("status") != "READY" or source_audit.get("research_only") is not True:
        return {**unavailable, "reason": "A READY research-only source independence audit is required."}
    if regime not in _ALLOWED_REGIMES:
        return {**unavailable, "reason": "A recognized decision-time regime is required."}
    if (isinstance(min_samples, bool) or not isinstance(min_samples, int)
            or min_samples < 2 or min_samples > 100000):
        return {**unavailable, "reason": "min_samples must be an integer from 2 to 100000."}
    if (isinstance(prior_strength, bool) or not isinstance(prior_strength, (int, float))
            or not math.isfinite(prior_strength) or prior_strength <= 0
            or prior_strength > 100000):
        return {**unavailable, "reason": "prior_strength must be finite and positive."}
    try:
        cutoff = _timestamp(as_of)
    except (TypeError, ValueError, OverflowError):
        return {**unavailable, "reason": "as_of must be timezone-aware."}

    framework_to_group = {}
    group_frameworks = {}
    for group in source_audit.get("groups", []):
        if not isinstance(group, dict) or isinstance(group.get("group_id"), bool) or not isinstance(group.get("group_id"), int):
            return {**unavailable, "reason": "Source audit group identity is malformed."}
        members = group.get("frameworks")
        if not isinstance(members, list) or not members:
            return {**unavailable, "reason": "Source audit group has no attested frameworks."}
        group_id = str(group["group_id"])
        group_frameworks[group_id] = set()
        for name in members:
            if not isinstance(name, str) or not name or name in framework_to_group:
                return {**unavailable, "reason": "Framework source-group mapping is ambiguous."}
            framework_to_group[name] = group_id
            group_frameworks[group_id].add(name)
    if not framework_to_group:
        return {**unavailable, "reason": "Source audit contains no eligible framework groups."}
    unknown = source_audit.get("unknown_frameworks", [])
    if unknown:
        return {**unavailable, "reason": "Unknown source relationships prevent safe adaptive weighting."}

    blocks = defaultdict(list)
    seen = set()
    for row in history:
        if not isinstance(row, dict):
            return {**unavailable, "reason": "Malformed historical evidence row."}
        framework = row.get("framework")
        if framework not in framework_to_group:
            return {**unavailable, "reason": "Historical framework is absent from the verified source audit."}
        block_id = row.get("independent_block_id")
        if not isinstance(block_id, str) or not block_id.strip():
            return {**unavailable, "reason": "Every historical row requires an attested independent_block_id."}
        if row.get("regime") != regime:
            continue
        outcome = row.get("outcome")
        if outcome not in _ALLOWED_OUTCOMES:
            return {**unavailable, "reason": "Historical outcome label is unsupported or incomplete."}
        try:
            decision = _timestamp(row.get("decision_time"))
            label_end = _timestamp(row.get("label_end_time"))
        except (TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Historical timestamps must be timezone-aware."}
        if label_end < decision:
            return {**unavailable, "reason": "Outcome label ends before its decision time."}
        if label_end > cutoff:
            continue
        key = (framework, block_id, decision.isoformat())
        if key in seen:
            return {**unavailable, "reason": "Duplicate framework decision record."}
        seen.add(key)
        blocks[(framework_to_group[framework], block_id)].append(outcome)

    # One result per source group and caller-attested independent block.
    group_samples = defaultdict(list)
    for (group_id, block_id), outcomes in blocks.items():
        if len(set(outcomes)) != 1:
            continue
        group_samples[group_id].append(outcomes[0])

    eligible = []
    for group_id in sorted(group_frameworks, key=lambda value: int(value)):
        outcomes = group_samples.get(group_id, [])
        if len(outcomes) < min_samples:
            continue
        wins = sum(value == "DIRECTION_MATCH" for value in outcomes)
        # Mismatch and no-follow-through both count as unsuccessful directional evidence.
        posterior = (wins + float(prior_strength) * 0.5) / (len(outcomes) + float(prior_strength))
        eligible.append((group_id, outcomes, wins, posterior))
    if not eligible:
        return {**unavailable, "status": "INSUFFICIENT_HISTORY",
                "reason": "No independent source group meets the minimum completed-sample requirement."}

    total = sum(item[3] for item in eligible)
    weights = []
    for group_id, outcomes, wins, posterior in eligible:
        weight = posterior / total
        weights.append({
            "source_group_id": int(group_id),
            "frameworks": sorted(group_frameworks[group_id]),
            "weight": round(weight, 8),
            "completed_independent_blocks": len(outcomes),
            "direction_match_count": wins,
            "unsuccessful_count": len(outcomes) - wins,
            "smoothed_reliability": round(posterior, 8),
        })
    return {
        "status": "READY", "as_of": cutoff.isoformat(), "regime": regime,
        "weights": weights, "sample_count": sum(item[1].__len__() for item in eligible),
        "eligible_source_group_count": len(weights),
        "excluded_source_group_count": len(group_frameworks) - len(weights),
        "methodology": [
            "Weights use only completed labels whose label_end_time is at or before as_of.",
            "Shared or overlapping evidence is collapsed to one caller-attested independent block per source group.",
            "A block with conflicting outcomes inside a shared-source group is excluded.",
            "Reliability uses a weak neutral 0.5 prior (default strength 1.0) with the disclosed prior strength, then eligible group reliabilities are normalized.",
            "Insufficient groups are omitted; no equal-weight or guessed fallback is substituted.",
            "These are historical evidence weights, not probabilities or trade recommendations.",
        ],
        "research_only": True, "actionable": False, "probabilities_available": False,
    }
