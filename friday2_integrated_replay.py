"""Sequential, side-effect-free integrated replay runner.

The caller supplies archived historical session/news evidence per decision.
No live provider, broker, filesystem state or alert integration is used.
"""
from __future__ import annotations

from datetime import datetime, timezone

from friday2_exit_simulation import simulate_exit_path
from friday2_replay import replay_decision_timeline
from friday2_replay_engine import evaluate_integrated_decision


def run_integrated_replay(
    candles_by_timeframe: dict,
    historical_context_provider,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    max_history: dict[str, int] | None = None,
) -> dict:
    """Run all real engines sequentially with replay-local signal deduplication.

    historical_context_provider(decision_time) must return archived context
    for that exact decision time. Missing context returns UNAVAILABLE through
    the adapter and cannot authorize a new entry.
    """
    if not callable(historical_context_provider):
        raise ValueError("historical_context_provider must be callable")
    seen_signal_ids: list[str] = []
    exit_results: list[dict] = []
    exit_signal_ids: set[str] = set()
    all_m5 = candles_by_timeframe.get("M5") if isinstance(candles_by_timeframe, dict) else None
    if not isinstance(all_m5, list):
        raise ValueError("candles_by_timeframe must contain an M5 list")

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
            signal = candidate.get("signal")
            if isinstance(signal_id, str) and signal_id and signal_id not in seen_signal_ids:
                seen_signal_ids.append(signal_id)
            if isinstance(signal_id, str) and signal_id and signal_id not in exit_signal_ids:
                if not isinstance(signal, dict):
                    outcome = {"status": "UNAVAILABLE", "reason": "Selected candidate has no signal object"}
                else:
                    # Future bars are selected only after the immutable M5 decision close.
                    future = []
                    for candle in all_m5:
                        try:
                            stamp = datetime.fromisoformat(candle.time.replace("Z", "+00:00"))
                            if stamp.tzinfo is not None and stamp.utcoffset() is not None and stamp.astimezone(timezone.utc) >= decision_time.astimezone(timezone.utc):
                                future.append(candle)
                        except (AttributeError, TypeError, ValueError):
                            outcome = {"status": "UNAVAILABLE", "reason": "Malformed M5 timestamp in future archive"}
                            break
                    else:
                        try:
                            outcome = simulate_exit_path(signal, future)
                        except (TypeError, ValueError) as exc:
                            outcome = {"status": "UNAVAILABLE", "reason": str(exc)}
                exit_results.append({"signal_id": signal_id, "decision_time": decision_time.isoformat(), "outcome": outcome})
                exit_signal_ids.add(signal_id)
            result["exit_simulation"] = exit_results[-1]["outcome"] if exit_results and exit_results[-1]["signal_id"] == signal_id else None
        return result

    decisions = replay_decision_timeline(
        candles_by_timeframe, evaluate, start_time=start_time, end_time=end_time,
        max_history=max_history,
    )
    eligible = sum(1 for item in decisions if item["result"].get("eligible") is True)
    closed = sum(1 for item in exit_results if item["outcome"].get("status") in ("TP2", "STOP", "TP1_THEN_STOP"))
    open_count = sum(1 for item in exit_results if item["outcome"].get("status") == "OPEN")
    return {
        "status": "COMPLETED_DIAGNOSTIC",
        "decision_count": len(decisions),
        "eligible_decision_count": eligible,
        "blocked_or_no_candidate_count": len(decisions) - eligible,
        "replay_local_seen_signal_count": len(seen_signal_ids),
        "decisions": decisions,
        "exit_simulation": {
            "status": "IDEALIZED_OHLC_DIAGNOSTIC_ONLY",
            "signal_count": len(exit_results),
            "closed_count": closed,
            "open_count": open_count,
            "unavailable_count": len(exit_results) - closed - open_count,
            "gross_realized_r_sum": round(sum(item["outcome"].get("realized_r", 0.0) for item in exit_results), 4),
            "outcomes": exit_results,
            "partial_fraction": 0.5,
            "partial_fraction_attestation": "NOT_ATTESTED_RESEARCH_DEFAULT",
        },
        "execution_simulation": "NOT_AVAILABLE: broker BID/ASK and costs are not attested",
        "historical_context_policy": (
            "Only caller-supplied time-indexed archived evidence is accepted; "
            "missing evidence fails closed."
        ),
        "live_trading_approved": False,
    }
