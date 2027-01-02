"""Evidence-only lifecycle grouping for MARKET RADAR event observations.

This module tracks repeated and conflicting observations around a mapped level.
It deliberately does not infer confirmation, trade outcome, or probability.
"""
from datetime import datetime, timezone
import math


def _time(value):
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware event timestamps required")
    return stamp.astimezone(timezone.utc)


def build_event_lifecycles(events, as_of=None, stale_after_seconds=1800,
                           max_events=5000):
    unavailable = {"status": "UNAVAILABLE", "lifecycles": [],
                   "research_only": True, "actionable": False}
    if (isinstance(max_events, bool) or not isinstance(max_events, int)
            or max_events < 1):
        return {**unavailable, "reason": "max_events must be a positive integer."}
    if not isinstance(events, list) or len(events) > max_events:
        return {**unavailable, "reason": "Events must be a bounded list."}
    if any(not isinstance(event, dict) for event in events):
        return {**unavailable, "reason": "Every event must be a record."}
    if (isinstance(stale_after_seconds, bool)
            or not isinstance(stale_after_seconds, (int, float))
            or not math.isfinite(stale_after_seconds) or stale_after_seconds <= 0):
        return {**unavailable, "reason": "stale_after_seconds must be finite and positive."}
    try:
        stamps = [_time(event.get("time")) for event in events]
        if any(not isinstance(event, dict) for event in events):
            raise ValueError("event must be a record")
        if any(right < left for left, right in zip(stamps, stamps[1:])):
            raise ValueError("events must be chronological")
        end = _time(as_of) if as_of is not None else (stamps[-1] if stamps else None)
        if stamps and end < stamps[-1]:
            raise ValueError("as_of cannot precede the latest event")
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        return {**unavailable, "reason": str(exc)}
    groups = {}
    directional_types = {
        "BUY_SIDE_SWEEP_REJECTION", "SELL_SIDE_SWEEP_REJECTION",
        "BUY_SIDE_BREAK_ACCEPTANCE_CANDIDATE",
        "SELL_SIDE_BREAK_ACCEPTANCE_CANDIDATE",
        "RANGE_EXPANSION_DISPLACEMENT",
    }
    for index, (event, stamp) in enumerate(zip(events, stamps)):
        try:
            price = event["level_price"]
            kind, source, provenance = (event["level_kind"], event["level_source"],
                                        event["level_provenance"])
            event_type = event["event_type"]
            if (isinstance(price, bool) or not isinstance(price, (int, float))
                    or not math.isfinite(price) or price <= 0
                    or kind not in ("BUY_SIDE", "SELL_SIDE")
                    or not isinstance(source, str) or not source.strip()
                    or not isinstance(provenance, str) or not provenance.strip()
                    or not isinstance(event_type, str) or not event_type.strip()):
                return {**unavailable, "reason": "Event level identity or type is invalid."}
            direction = event.get("directional_hypothesis", "UNRESOLVED")
            if event_type in directional_types and direction not in ("UP", "DOWN", "FLAT", "UNRESOLVED"):
                return {**unavailable, "reason": "Directional hypothesis is invalid."}
            key = (float(price), kind, source, provenance)
            group = groups.setdefault(key, {
                "level_price": float(price), "level_kind": kind,
                "level_source": source, "level_provenance": provenance,
                "first_seen": event["time"], "last_seen": event["time"],
                "event_types": [], "observation_count": 0,
                "directional_observations": [], "event_indices": [],
            })
            group["last_seen"] = event["time"]
            group["observation_count"] += 1
            group["event_indices"].append(index)
            if event_type not in group["event_types"]:
                group["event_types"].append(event_type)
            if event_type in directional_types and direction in ("UP", "DOWN"):
                group["directional_observations"].append(direction)
        except (KeyError, TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Event schema is incomplete or invalid."}

    lifecycles = []
    for group in groups.values():
        directions = set(group["directional_observations"])
        if len(directions) > 1:
            state = "CONFLICTED"
        elif group["directional_observations"]:
            state = "DEVELOPING" if len(group["directional_observations"]) == 1 else "REPEATED_EVIDENCE"
        else:
            state = "DETECTED"
        age = (end - _time(group["last_seen"])).total_seconds() if end else 0.0
        stale = age > stale_after_seconds
        lifecycles.append({
            **group,
            "directional_observations": list(group["directional_observations"]),
            "state": "STALE" if stale else state,
            "underlying_state": state,
            "age_seconds": round(age, 3),
            "stale_after_seconds": stale_after_seconds,
            "outcome": "NOT_EVALUATED",
            "probability": None,
        })
    lifecycles.sort(key=lambda item: (_time(item["first_seen"]), item["level_source"],
                                      item["level_price"]))
    return {"status": "READY", "as_of": end.isoformat() if end else None,
            "lifecycle_count": len(lifecycles), "lifecycles": lifecycles,
            "limitations": [
                "Repeated evidence is not statistical confirmation or a trade outcome.",
                "Conflicting directions remain explicitly unresolved.",
                "Staleness is a configurable elapsed-time label, not invalidation.",
                "OHLC observations do not prove hidden liquidity or order flow.",
            ], "research_only": True, "actionable": False}
