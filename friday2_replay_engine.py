"""Real strategy-engine adapter for one leakage-safe replay decision.

All input candles must already be sliced by replay_decision_timeline.
Historical session/news evidence is explicit and never fetched or guessed.
"""
from __future__ import annotations

from datetime import datetime

from friday2_core import analyze_xauusd_setup, atr
from friday2_plans import (
    analyze_plan_a_setup, analyze_plan_b_setup, analyze_plan_c_setup,
)
from friday2_chaos import assess_market_chaos
from friday2_traps import detect_trap
from friday2_timeframes import build_h4_context
from friday2_replay_pipeline import evaluate_replay_gates


# Match the exact history windows requested by the read-only live scanner.
# This keeps replay detector complexity bounded without inventing a new
# strategy lookback. These fetch sizes are operational parity, not calibrated
# or independently attested trading thresholds.
ENGINE_HISTORY_LIMITS = {"M5": 180, "M15": 180, "H1": 120, "H4": 120}


def evaluate_integrated_decision(
    decision_time: datetime,
    closed_by_timeframe: dict,
    historical_global_context: dict,
    seen_signal_ids: list[str] | None = None,
) -> dict:
    """Run baseline + Plans A/B/C and all downstream gates at one replay time.

    historical_global_context must contain session_status, news_status and
    news_checked_at from independently archived, time-appropriate evidence.
    Missing evidence is passed as UNAVAILABLE and blocks new-entry eligibility.
    No network, state mutation, alert or order side effect occurs here.
    """
    if not isinstance(decision_time, datetime) or decision_time.tzinfo is None or decision_time.utcoffset() is None:
        raise ValueError("decision_time must be timezone-aware")
    if not isinstance(closed_by_timeframe, dict):
        raise ValueError("closed_by_timeframe must be an object")
    if not isinstance(historical_global_context, dict):
        raise ValueError("historical_global_context must be an object")
    if not isinstance(seen_signal_ids, (list, type(None))):
        raise ValueError("seen_signal_ids must be a list or None")

    required = ("M5", "M15", "H1")
    if any(not isinstance(closed_by_timeframe.get(tf), list) for tf in required):
        raise ValueError("M5, M15 and H1 as-of candle lists are required")
    h4_rows = closed_by_timeframe.get("H4", [])
    if not isinstance(h4_rows, list):
        raise ValueError("H4 as-of candles must be a list")
    # Keep only the latest as-of candles that the live scanner itself requests.
    # The input arrays have already been sliced at decision_time, so this
    # truncation cannot introduce future bars or alter candle-close eligibility.
    data = {
        tf: closed_by_timeframe[tf][-ENGINE_HISTORY_LIMITS[tf]:]
        for tf in required
    }
    h4_rows = h4_rows[-ENGINE_HISTORY_LIMITS["H4"]:]

    # All four analyzers receive exactly the same already-sliced as-of histories.
    baseline = analyze_xauusd_setup(data, decision_time, seen_signal_ids)
    plan_a = analyze_plan_a_setup(data, decision_time, seen_signal_ids)
    plan_b = analyze_plan_b_setup(data, decision_time, seen_signal_ids)
    plan_c = analyze_plan_c_setup(data, decision_time, seen_signal_ids)

    m5 = data["M5"]
    m5_atr = atr(m5)
    chaos = assess_market_chaos(m5)
    trap = detect_trap(m5, m5_atr if m5_atr is not None else 0)
    h4_context = build_h4_context(h4_rows)

    gates = evaluate_replay_gates(
        detector_results={
            "baseline": baseline,
            "plan_a": plan_a,
            "plan_b": plan_b,
            "plan_c": plan_c,
        },
        chaos=chaos,
        trap=trap,
        session_status=historical_global_context.get("session_status", "UNAVAILABLE"),
        news_status=historical_global_context.get("news_status", "UNAVAILABLE"),
        news_checked_at=historical_global_context.get("news_checked_at"),
        decision_time=decision_time,
        news_coverage_attested=historical_global_context.get("news_coverage_attested", False),
        h4_context=h4_context,
    )
    gates["engine_execution"] = {
        "baseline": "RAN",
        "plan_a": "RAN",
        "plan_b": "RAN",
        "plan_c": "RAN",
        "as_of_timeframe_counts": {tf: len(rows) for tf, rows in closed_by_timeframe.items()},
        "engine_input_timeframe_counts": {
            **{tf: len(rows) for tf, rows in data.items()},
            "H4": len(h4_rows),
        },
        "engine_history_limits": dict(ENGINE_HISTORY_LIMITS),
        "historical_context_supplied": {
            "session_status": historical_global_context.get("session_status", "UNAVAILABLE"),
            "news_status": historical_global_context.get("news_status", "UNAVAILABLE"),
            "news_checked_at": historical_global_context.get("news_checked_at"),
            "news_coverage_attested": historical_global_context.get("news_coverage_attested", False),
        },
    }
    return gates
