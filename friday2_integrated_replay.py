"""Sequential, side-effect-free integrated replay runner.

The caller supplies archived historical session/news evidence per decision.
No live provider, broker, filesystem state or alert integration is used.
"""
from __future__ import annotations

from datetime import datetime

from friday2_replay import replay_decision_timeline
from friday2_replay_engine import evaluate_integrated_decision


def run_integrated_replay(
    candles_by_timeframe: dict,
    historical_context_provider,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> dict:
    """Run all real engines sequentially with replay-local signal deduplication.

    historical_context_provider(decision_time) must return archived context
    for that exact decision time. Missing context returns UNAVAILABLE through
    the adapter and cannot authorize a new entry.
    """
    if not callable(historical_context_provider):
        raise ValueError("historical_context_provider must be callable")
    seen_signal_ids: list[str] = []

    def evaluate(decision_time, closed_by_timeframe):
        context = historical_context_provider(decision_time)
        if context is None:
            context = {}
        if not isinstance(context, dict):
            raise ValueError("historical context provider must return an object")
        result = evaluate_integrated_decision(
            decision_time, closed_by_timeframe, context,
            seen_signal_ids=list(seen_signal_ids),
        )
        selected = result.get("selected_plan")
        if result.get("eligible") is True and selected:
            candidate = result.get("plans", {}).get(selected, {})
            signal_id = candidate.get("signal_id")
            if isinstance(signal_id, str) and signal_id and signal_id not in seen_signal_ids:
                seen_signal_ids.append(signal_id)
        return result

    decisions = replay_decision_timeline(
        candles_by_timeframe, evaluate, start_time=start_time, end_time=end_time
    )
    eligible = sum(1 for item in decisions if item["result"].get("eligible") is True)
    return {
        "status": "COMPLETED_DIAGNOSTIC",
        "decision_count": len(decisions),
        "eligible_decision_count": eligible,
        "blocked_or_no_candidate_count": len(decisions) - eligible,
        "replay_local_seen_signal_count": len(seen_signal_ids),
        "decisions": decisions,
        "execution_simulation": "NOT_AVAILABLE: broker BID/ASK and costs are not attested",
        "historical_context_policy": (
            "Only caller-supplied time-indexed archived evidence is accepted; "
            "missing evidence fails closed."
        ),
        "live_trading_approved": False,
    }
