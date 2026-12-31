"""Deterministic post-detector gate orchestration for integrated replay.

The caller must supply detector outputs computed from closed candles sliced
as-of the decision timestamp. This module does not fetch data or infer missing
historical news/session evidence.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime

from friday2_arbitration import arbitrate_candidates
from friday2_global_risk import assess_global_risk


PLAN_KEYS = ("baseline", "plan_a", "plan_b", "plan_c")


def evaluate_replay_gates(
    detector_results: dict,
    chaos: dict,
    trap: dict,
    session_status: str,
    news_status: str,
    news_checked_at: str | None,
    decision_time: datetime,
    h4_context: dict | None = None,
    news_coverage_attested: bool = False,
) -> dict:
    """Apply preview-equivalent arbitration, chaos, trap and global gates.

    Detector results must already be computed exclusively from as-of closed
    candles. H4 remains informational. Missing diagnostics fail closed.
    """
    if not isinstance(detector_results, dict):
        raise ValueError("detector_results must be an object")
    if not isinstance(decision_time, datetime) or decision_time.tzinfo is None or decision_time.utcoffset() is None:
        raise ValueError("decision_time must be timezone-aware")
    if not isinstance(chaos, dict) or not isinstance(trap, dict):
        raise ValueError("chaos and trap diagnostics must be objects")

    results = {key: deepcopy(detector_results.get(key, {
        "status": "UNAVAILABLE", "reason": "Detector result missing"
    })) for key in PLAN_KEYS}
    if any(not isinstance(value, dict) for value in results.values()):
        raise ValueError("each detector result must be an object")

    trace = []
    arbitration = arbitrate_candidates(results)
    trace.append({"gate": "CROSS_PLAN_ARBITRATION", "status": arbitration["status"],
                  "reason": arbitration.get("reason")})
    if arbitration.get("status") == "NO_TRADE":
        for item in results.values():
            if item.get("status") == "CANDIDATE":
                item["status"] = "NO_TRADE"
                item["reason"] = "CROSS_PLAN_ARBITRATION: " + arbitration["reason"]

    chaos_status = chaos.get("status", "UNAVAILABLE")
    trace.append({"gate": "CHAOS_SHIELD", "status": chaos_status})
    if chaos_status != "CLEAR":
        for item in results.values():
            if item.get("status") == "CANDIDATE":
                item["status"] = "NO_TRADE"
                item["reason"] = "CHAOS_SHIELD: " + str(chaos.get("reason", "Unavailable"))

    trap_blocks = trap.get("entry_block") is True or trap.get("status") in ("UNAVAILABLE", "NO_TRADE")
    trace.append({"gate": "TRAP_DETECTION", "status": trap.get("status", "UNAVAILABLE")})
    if trap_blocks:
        for item in results.values():
            if item.get("status") == "CANDIDATE":
                item["status"] = "NO_TRADE"
                item["reason"] = "TRAP_DETECTION: " + str(trap.get("reason", "Unavailable"))

    global_risk = assess_global_risk(
        decision_time, session_status=session_status, news_status=news_status,
        news_checked_at=news_checked_at,
        news_coverage_attested=news_coverage_attested,
    )
    trace.append({"gate": "GLOBAL_RISK", "status": global_risk["status"],
                  "reason": global_risk["reason"]})
    if not global_risk["allow_new_entries"]:
        for item in results.values():
            if item.get("status") == "CANDIDATE":
                item["status"] = "NO_TRADE"
                item["reason"] = "GLOBAL_RISK: " + global_risk["reason"]

    selected = arbitration.get("selected") if arbitration.get("status") == "SELECTED" else None
    eligible = bool(selected and results[selected].get("status") == "CANDIDATE"
                    and global_risk["allow_new_entries"]
                    and chaos_status == "CLEAR" and not trap_blocks)
    h4 = deepcopy(h4_context) if isinstance(h4_context, dict) else {
        "status": "UNAVAILABLE", "bias": "UNKNOWN",
        "reason": "H4 context not supplied"
    }
    return {
        "status": "ELIGIBLE_DIAGNOSTIC" if eligible else "BLOCKED_OR_NO_CANDIDATE",
        "decision_time": decision_time.isoformat(),
        "selected_plan": selected if eligible else None,
        "eligible": eligible,
        "plans": results,
        "arbitration": arbitration,
        "chaos_shield": deepcopy(chaos),
        "trap_diagnostics": deepcopy(trap),
        "global_risk": global_risk,
        "h4_context": h4,
        "h4_trade_filter_applied": False,
        "gate_trace": trace,
        "execution_simulation": "NOT_AVAILABLE: broker BID/ASK and costs are not attested",
        "note": "Diagnostic orchestration only; no orders, alerts, or persistent state writes.",
    }
