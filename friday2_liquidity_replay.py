"""Bounded causal replay for liquidity/structure intelligence.

Snapshots are computed from historical prefixes only. Future candles are read
solely for descriptive excursion labels and never enter the decision snapshot.
"""
from __future__ import annotations

from friday2_liquidity_intelligence import _valid_timeframe_candles, analyze_liquidity_structure


MAX_REPLAY_CANDLES_PER_TIMEFRAME = 500
MAX_REPLAY_SNAPSHOTS = 200


def replay_liquidity_structure(candles_by_timeframe: dict, warmup: int = 60,
                               step: int = 24, future_horizon: int = 12,
                               max_snapshots: int = MAX_REPLAY_SNAPSHOTS) -> dict:
    if not isinstance(candles_by_timeframe, dict) or not candles_by_timeframe:
        return {"status": "UNAVAILABLE", "research_only": True,
                "reason": "No candle archive supplied.", "snapshots": []}
    for name, value in (("warmup", warmup), ("step", step),
                        ("future_horizon", future_horizon),
                        ("max_snapshots", max_snapshots)):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            return {"status": "UNAVAILABLE", "research_only": True,
                    "reason": name + " must be a positive integer.", "snapshots": []}
    if max_snapshots > MAX_REPLAY_SNAPSHOTS:
        return {"status": "UNAVAILABLE", "research_only": True,
                "reason": "Snapshot limit exceeds configured safe maximum.", "snapshots": []}
    for timeframe, candles in candles_by_timeframe.items():
        if isinstance(candles, list) and len(candles) > MAX_REPLAY_CANDLES_PER_TIMEFRAME:
            return {"status": "UNAVAILABLE", "research_only": True,
                    "reason": "Replay candle limit exceeded for " + str(timeframe),
                    "snapshots": []}
        if not _valid_timeframe_candles(candles, timeframe):
            return {"status": "UNAVAILABLE", "research_only": True,
                    "reason": "Invalid closed-candle archive for " + str(timeframe),
                    "snapshots": []}

    snapshots = []
    for timeframe, candles in sorted(candles_by_timeframe.items()):
        if len(candles) < warmup:
            continue
        for end in range(warmup, len(candles) + 1, step):
            if len(snapshots) >= max_snapshots:
                return {"status": "LIMIT_REACHED", "research_only": True,
                        "actionable": False, "snapshot_count": len(snapshots),
                        "snapshots": snapshots,
                        "reason": "Replay stopped at configured snapshot limit."}
            prefix = candles[:end]
            result = analyze_liquidity_structure({timeframe: prefix})
            if result.get("status") != "READY":
                continue
            item = result["timeframes"][timeframe]
            close = prefix[-1].close
            future = candles[end:end + future_horizon]
            future_label = {
                "status": "AVAILABLE" if future else "HORIZON_UNAVAILABLE",
                "bars": len(future),
                "max_up_points": round(max(0.0, max((c.high - close for c in future), default=0.0)), 5)
                    if future else None,
                "max_down_points": round(max(0.0, max((close - c.low for c in future), default=0.0)), 5)
                    if future else None,
                "label_only_not_used_for_snapshot": True,
            }
            snapshots.append({
                "timeframe": timeframe,
                "decision_time": prefix[-1].time,
                "closed_candles_seen": len(prefix),
                "snapshot": {
                    "liquidity": item["liquidity"],
                    "structure": item["structure"],
                    "zones": item["zones"],
                    "trap_hypotheses": item["trap_hypotheses"],
                },
                "future_excursion_label": future_label,
                "research_only": True,
                "actionable": False,
            })
    return {"status": "READY" if snapshots else "INSUFFICIENT_HISTORY",
            "research_only": True, "actionable": False,
            "method": "PREFIX_ONLY_CAUSAL_SNAPSHOTS",
            "future_data_policy": "Future candles are used only for separate excursion labels.",
            "snapshot_count": len(snapshots), "snapshots": snapshots}
