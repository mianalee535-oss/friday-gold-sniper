"""Conservative cross-plan arbitration for F.R.I.D.A.Y. 2.0.

Until a validated priority model exists, simultaneous candidates are rejected
rather than selecting a winner by an uncalibrated score.
"""
from __future__ import annotations

from math import isfinite


def arbitrate_candidates(candidates: dict) -> dict:
    if not isinstance(candidates, dict):
        return {"status": "NO_TRADE", "reason": "Candidate set must be an object",
                "selected": None, "rejected": []}
    active = []
    for name, item in candidates.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            return {"status": "NO_TRADE", "reason": "Malformed candidate entry",
                    "selected": None, "rejected": []}
        if item.get("status") != "CANDIDATE":
            continue
        signal = item.get("signal")
        if not isinstance(signal, dict):
            return {"status": "NO_TRADE",
                    "reason": f"{name} candidate has no validated signal object",
                    "selected": None, "rejected": [name]}
        direction = signal.get("direction")
        if direction not in ("BUY", "SELL"):
            return {"status": "NO_TRADE",
                    "reason": f"{name} candidate has invalid direction",
                    "selected": None, "rejected": [name]}
        levels = [signal.get(k) for k in ("entry", "stop", "target1", "target2")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not isfinite(v) for v in levels):
            return {"status": "NO_TRADE",
                    "reason": f"{name} candidate has incomplete or non-finite risk levels",
                    "selected": None, "rejected": [name]}
        entry, stop, target1, target2 = levels
        ordered = stop < entry < target1 < target2 if direction == "BUY" else target2 < target1 < entry < stop
        if not ordered:
            return {"status": "NO_TRADE",
                    "reason": f"{name} candidate levels are not strictly ordered",
                    "selected": None, "rejected": [name]}
        risk = abs(entry - stop)
        if not isfinite(risk) or risk <= 0 or risk > 11.0:
            return {"status": "NO_TRADE",
                    "reason": f"{name} candidate violates hard 11-point stop cap",
                    "selected": None, "rejected": [name]}
        active.append((name, direction, signal))

    if not active:
        return {"status": "NO_CANDIDATE", "reason": "No active plan candidates",
                "selected": None, "rejected": []}
    if len(active) > 1:
        directions = sorted({entry[1] for entry in active})
        reason = ("Opposite-direction candidates conflict" if len(directions) > 1
                  else "Multiple simultaneous candidates; no calibrated plan priority exists")
        return {"status": "NO_TRADE", "reason": reason,
                "selected": None, "rejected": [entry[0] for entry in active],
                "candidate_count": len(active), "directions": directions}
    name, direction, signal = active[0]
    return {"status": "SELECTED", "reason": "Single validated candidate; no cross-plan conflict",
            "selected": name, "direction": direction, "signal": signal, "rejected": []}
