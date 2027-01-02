"""Cross-framework evidence aggregation for F.R.I.D.A.Y. MARKET RADAR.

Consumes already-computed, provenance-tagged observations from named
frameworks. It does not run framework detectors, infer probability, or create
trade instructions. Agreement counts framework labels, not statistical
independence; shared underlying data may make observations dependent.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math

FRAMEWORKS = {"AUCTION", "WYCKOFF", "STRUCTURE", "VOLATILITY", "LIQUIDITY"}
DIRECTIONS = {"BULLISH", "BEARISH", "NEUTRAL", "UNRESOLVED"}


def _time(value):
    if not isinstance(value, str) or not value:
        raise ValueError("timezone-aware observation timestamps required")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware observation timestamps required")
    return stamp.astimezone(timezone.utc)


def aggregate_framework_evidence(observations, as_of, stale_after_seconds=1800,
                                 max_observations=5000):
    """Aggregate framework-level agreement/disagreement without scoring it."""
    unavailable = {
        "status": "UNAVAILABLE", "alignment": "INSUFFICIENT",
        "direction": "UNRESOLVED", "frameworks": [], "observations": [],
        "research_only": True, "actionable": False,
    }
    if (isinstance(max_observations, bool) or not isinstance(max_observations, int)
            or max_observations < 1):
        return {**unavailable, "reason": "max_observations must be a positive integer."}
    if not isinstance(observations, list) or len(observations) > max_observations:
        return {**unavailable, "reason": "Observations must be a bounded list."}
    if (isinstance(stale_after_seconds, bool)
            or not isinstance(stale_after_seconds, (int, float))
            or not math.isfinite(stale_after_seconds) or stale_after_seconds <= 0):
        return {**unavailable, "reason": "stale_after_seconds must be finite and positive."}
    try:
        end = _time(as_of)
    except (TypeError, ValueError, OverflowError) as exc:
        return {**unavailable, "reason": str(exc)}

    clean = []
    seen = set()
    for raw in observations:
        if not isinstance(raw, dict):
            return {**unavailable, "reason": "Every observation must be a record."}
        framework = raw.get("framework")
        observation_id = raw.get("observation_id")
        direction = raw.get("direction")
        classification = raw.get("classification")
        source_id = raw.get("source_id")
        provenance = raw.get("provenance")
        timeframe = raw.get("timeframe")
        if (not isinstance(framework, str) or framework not in FRAMEWORKS
                or not isinstance(observation_id, str) or not observation_id.strip()
                or observation_id in seen
                or not isinstance(direction, str) or direction not in DIRECTIONS
                or not isinstance(classification, str) or not classification.strip()
                or not isinstance(source_id, str) or not source_id.strip()
                or not isinstance(provenance, str) or not provenance.strip()
                or not isinstance(timeframe, str) or not timeframe.strip()):
            return {**unavailable, "reason": "Observation identity, direction or provenance is invalid."}
        try:
            stamp = _time(raw.get("observed_at"))
        except (TypeError, ValueError, OverflowError) as exc:
            return {**unavailable, "reason": str(exc)}
        if stamp > end:
            return {**unavailable, "reason": "Future-dated framework evidence is not accepted."}
        seen.add(observation_id)
        age = (end - stamp).total_seconds()
        clean.append({
            "framework": framework, "observation_id": observation_id,
            "observed_at": stamp.isoformat(), "direction": direction,
            "classification": classification, "source_id": source_id,
            "provenance": provenance, "timeframe": timeframe,
            "age_seconds": round(age, 3),
            "stale_after_seconds": stale_after_seconds,
            "state": "STALE" if age > stale_after_seconds else "ACTIVE",
        })

    grouped = {}
    for item in clean:
        grouped.setdefault(item["framework"], []).append(item)

    framework_rows = []
    for name in sorted(grouped):
        items = grouped[name]
        active = [item for item in items if item["state"] == "ACTIVE"]
        directions = sorted({item["direction"] for item in active
                             if item["direction"] in {"BULLISH", "BEARISH"}})
        if not active:
            state, direction = "STALE", "UNRESOLVED"
        elif len(directions) > 1:
            state, direction = "CONFLICTED", "UNRESOLVED"
        elif directions:
            state, direction = "DIRECTIONAL", directions[0]
        elif any(item["direction"] == "NEUTRAL" for item in active):
            state, direction = "NEUTRAL", "NEUTRAL"
        else:
            state, direction = "UNRESOLVED", "UNRESOLVED"
        framework_rows.append({
            "framework": name, "state": state, "direction": direction,
            "observation_count": len(items), "active_count": len(active),
            "stale_count": len(items) - len(active),
            "directions": directions,
            "observation_ids": [item["observation_id"] for item in items],
        })

    directional = [item for item in framework_rows if item["state"] == "DIRECTIONAL"]
    active_directions = {item["direction"] for item in directional}
    conflicted = any(item["state"] == "CONFLICTED" for item in framework_rows)
    if len(active_directions) > 1:
        alignment, direction = "CROSS_FRAMEWORK_DISAGREEMENT", "UNRESOLVED"
    elif conflicted:
        alignment, direction = "FRAMEWORK_CONFLICT", "UNRESOLVED"
    elif len(directional) >= 2:
        direction = directional[0]["direction"]
        alignment = "ALIGNED_" + direction
    elif len(directional) == 1:
        direction = directional[0]["direction"]
        alignment = "SINGLE_FRAMEWORK"
    elif any(item["state"] == "NEUTRAL" for item in framework_rows):
        alignment, direction = "NEUTRAL", "NEUTRAL"
    else:
        alignment, direction = "INSUFFICIENT", "UNRESOLVED"

    return {
        "status": "READY", "as_of": end.isoformat(),
        "alignment": alignment, "direction": direction,
        "framework_count": len(framework_rows),
        "directional_framework_count": len(directional),
        "frameworks": framework_rows, "observations": clean,
        "limitations": [
            "Agreement counts distinct framework labels, not statistically independent evidence.",
            "Frameworks may share underlying OHLC or source data; source dependence is not measured.",
            "A framework conflict or cross-framework disagreement is unresolved, not a directional signal.",
            "No probability, calibrated confidence, trade outcome or actionable instruction is produced.",
            "Stale observations are retained for audit but excluded from current alignment.",
        ],
        "research_only": True, "actionable": False,
    }
