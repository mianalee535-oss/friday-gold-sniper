"""Narrow adapters from AURA detector reports to evidence findings.

Adapters preserve detector state and never upgrade an observation into a
verified directional finding. Source identifiers must be supplied by caller.
"""
from __future__ import annotations

from math import isfinite

from aura_reasoning import Finding


def momentum_finding(report, *, source_id: str) -> Finding:
    """Convert one momentum report without inventing a direction or confidence."""
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("source_id must be a non-empty string")
    state = getattr(report, "state", None)
    event = getattr(report, "event", None)
    if state != "VERIFIED":
        return Finding("momentum_expansion", "NEUTRAL", "UNAVAILABLE",
                       ("Momentum detector did not validate its input.",), source_id)
    if event is None:
        return Finding("momentum_expansion", "NEUTRAL", "OBSERVED",
                       ("No qualifying momentum expansion was observed.",), source_id)
    direction = getattr(event, "direction", None)
    values = (getattr(event, "net_move", None),
              getattr(event, "net_move_atr", None),
              getattr(event, "expansion_ratio", None))
    if (not isinstance(direction, str) or direction not in {"BULLISH", "BEARISH"}
            or any(isinstance(x, bool) or not isinstance(x, (int, float))
                   or not isfinite(x) for x in values)):
        return Finding("momentum_expansion", "NEUTRAL", "UNAVAILABLE",
                       ("Momentum event fields are malformed.",), source_id)
    return Finding(
        "momentum_expansion", direction, "VERIFIED",
        (f"Directional move: {event.net_move}.",
         f"Move in prior ATR units: {event.net_move_atr:.4f}.",
         f"Latest true-range expansion ratio: {event.expansion_ratio:.4f}.",
         "Price-only displacement; not proof of order flow."),
        source_id)


def auction_finding(report) -> Finding:
    """Convert a validated auction report while preserving profile provenance."""
    source_id = getattr(report, "source_id", None)
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("auction report must carry a non-empty evidence source_id")
    if getattr(report, "state", None) != "VERIFIED":
        return Finding("auction_profile", "NEUTRAL", "UNAVAILABLE",
                       ("Auction profile did not validate.",), source_id)
    direction = getattr(report, "direction", None)
    classification = getattr(report, "classification", None)
    reason = getattr(report, "reason", None)
    if (not isinstance(direction, str) or direction not in {"BULLISH", "BEARISH", "NEUTRAL"}
            or not isinstance(classification, str) or not classification
            or not isinstance(reason, str)):
        return Finding("auction_profile", "NEUTRAL", "UNAVAILABLE",
                       ("Auction report fields are malformed.",), source_id)
    status = "VERIFIED" if direction in {"BULLISH", "BEARISH"} else "OBSERVED"
    return Finding("auction_profile", direction, status,
                   (f"Auction classification: {classification}.", reason),
                   source_id)
