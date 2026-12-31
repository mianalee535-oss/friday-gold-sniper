"""Causal, plan-separated historical candidate replay (not a P&L backtest)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Callable

from friday2_core import Candle
from friday2_plans import analyze_plan_a_setup, analyze_plan_b_setup, analyze_plan_c_setup


TIMEFRAME_MINUTES = {"M5": 5, "M15": 15, "H1": 60}
PLAN_ANALYZERS: dict[str, Callable] = {
    "A": analyze_plan_a_setup,
    "B": analyze_plan_b_setup,
    "C": analyze_plan_c_setup,
}


def _stamp(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Candle timestamps must include a timezone")
    return result.astimezone(timezone.utc)


def closed_slice(rows: list[Candle], interval_minutes: int,
                 decision_time: datetime) -> list[Candle]:
    """Return only candles whose full interval has closed by decision_time."""
    if decision_time.tzinfo is None:
        raise ValueError("decision_time must be timezone-aware")
    if interval_minutes not in TIMEFRAME_MINUTES.values():
        raise ValueError("Unsupported timeframe interval")
    cutoff = decision_time.astimezone(timezone.utc)
    selected = []
    previous = None
    for candle in rows:
        if not isinstance(candle, Candle):
            raise ValueError("Input contains a non-Candle row")
        stamp = _stamp(candle.time)
        if previous is not None and stamp <= previous:
            raise ValueError("Input candles must be strictly chronological and unique")
        previous = stamp
        if stamp + timedelta(minutes=interval_minutes) <= cutoff:
            selected.append(candle)
    return selected


def run_plan_candidate_replay(candles_by_timeframe: dict[str, list[Candle]],
                              start: datetime | None = None,
                              end: datetime | None = None) -> dict:
    """Run all plans independently at every eligible M5 close.

    This records candidate/WAIT diagnostics only. It deliberately does not
    simulate entries, exits, fills, costs, or realized performance.
    """
    if not isinstance(candles_by_timeframe, dict) or any(
        tf not in candles_by_timeframe or not isinstance(candles_by_timeframe[tf], list)
        for tf in TIMEFRAME_MINUTES
    ):
        raise ValueError("M5, M15 and H1 candle lists are required")
    if start is not None and start.tzinfo is None:
        raise ValueError("start must be timezone-aware")
    if end is not None and end.tzinfo is None:
        raise ValueError("end must be timezone-aware")
    if start is not None and end is not None and start >= end:
        raise ValueError("start must precede end")

    ledgers = {plan: [] for plan in PLAN_ANALYZERS}
    for m5_candle in candles_by_timeframe["M5"]:
        decision_time = _stamp(m5_candle.time) + timedelta(minutes=5)
        if start is not None and decision_time < start.astimezone(timezone.utc):
            continue
        if end is not None and decision_time > end.astimezone(timezone.utc):
            continue
        sliced = {
            tf: closed_slice(candles_by_timeframe[tf], minutes, decision_time)
            for tf, minutes in TIMEFRAME_MINUTES.items()
        }
        for plan, analyzer in PLAN_ANALYZERS.items():
            result = analyzer(sliced, decision_time)
            if not isinstance(result, dict):
                result = {"status": "INVALID_RESULT", "reason": "Analyzer returned non-dict"}
            ledgers[plan].append({
                "plan": plan,
                "decision_time": decision_time.isoformat(),
                "status": str(result.get("status", "UNKNOWN")),
                "reason": str(result.get("reason", "")),
                "signal_id": result.get("signal_id"),
                "direction": result.get("direction"),
                "result": result,
            })

    summaries = {}
    for plan, rows in ledgers.items():
        counts = Counter(row["status"] for row in rows)
        candidates = sum(row["status"] == "CANDIDATE" for row in rows)
        summaries[plan] = {
            "status": ("CANDIDATES_FOUND" if candidates else\n                       "EVALUATED_NO_CANDIDATES" if rows else "NOT_EVALUATED"),
            "decision_count": len(rows),
            "candidate_count": candidates,
            "status_counts": dict(sorted(counts.items())),
            "reason_counts": dict(sorted(Counter(
                row["reason"] for row in rows if row["reason"]
            ).items())),
        }
    return {
        "schema_version": 1,
        "mode": "CAUSAL_PLAN_CANDIDATE_DIAGNOSTIC_ONLY",
        "performance_evaluated": False,
        "live_trading_approved": False,
        "summaries": summaries,
        "ledgers": ledgers,
    }
