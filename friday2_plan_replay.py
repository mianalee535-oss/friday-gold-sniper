"""Causal, plan-separated historical candidate replay (not a P&L backtest)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Callable
from time import perf_counter

from friday2_core import Candle, ema_prefix_series
from friday2_plans import (
    _REPLAY_VALIDATION_TOKEN,
    _build_plan_b_swing_cache,
    analyze_plan_a_setup,
    analyze_plan_b_setup,
    analyze_plan_c_setup,
)


class _CandlePrefix(list):
    """Read-only list-compatible view over a closed prefix of an archive list."""

    __slots__ = ("_rows", "_stop")

    def __init__(self, rows: list[Candle], stop: int):
        self._rows = rows
        self._stop = stop

    def __len__(self):
        return self._stop

    def __iter__(self):
        for index in range(self._stop):
            yield self._rows[index]

    def __reversed__(self):
        for index in range(self._stop - 1, -1, -1):
            yield self._rows[index]

    def __getitem__(self, index):
        if isinstance(index, slice):
            start, stop, step = index.indices(self._stop)
            return [self._rows[i] for i in range(start, stop, step)]
        if not isinstance(index, int):
            raise TypeError("Candle prefix indices must be integers or slices")
        if index < 0:
            index += self._stop
        if index < 0 or index >= self._stop:
            raise IndexError("Candle prefix index out of range")
        return self._rows[index]

    def _immutable(self, *args, **kwargs):
        raise TypeError("Candle prefix views are read-only")

    append = clear = extend = insert = pop = remove = reverse = sort = _immutable
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _immutable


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


def _validated_series(rows: list[Candle]) -> list[datetime]:
    """Validate a timeframe once and return its normalized candle starts."""
    stamps = []
    previous = None
    for candle in rows:
        if not isinstance(candle, Candle):
            raise ValueError("Input contains a non-Candle row")
        stamp = _stamp(candle.time)
        values = (candle.open, candle.high, candle.low, candle.close)
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
                   and value == value and abs(value) != float("inf") and value > 0
                   for value in values):
            raise ValueError("Input candle contains invalid OHLC values")
        if (candle.low > min(candle.open, candle.close)
                or candle.high < max(candle.open, candle.close)
                or candle.low > candle.high):
            raise ValueError("Input candle contains inconsistent OHLC values")
        if previous is not None and stamp <= previous:
            raise ValueError("Input candles must be strictly chronological and unique")
        stamps.append(stamp)
        previous = stamp
    return stamps


def closed_slice(rows: list[Candle], interval_minutes: int,
                 decision_time: datetime) -> list[Candle]:
    """Return only candles whose full interval has closed by decision_time."""
    from bisect import bisect_right

    if decision_time.tzinfo is None:
        raise ValueError("decision_time must be timezone-aware")
    if interval_minutes not in TIMEFRAME_MINUTES.values():
        raise ValueError("Unsupported timeframe interval")
    stamps = _validated_series(rows)
    cutoff = decision_time.astimezone(timezone.utc) - timedelta(minutes=interval_minutes)
    return rows[:bisect_right(stamps, cutoff)]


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

    from bisect import bisect_left, bisect_right

    # Validate and normalize each archive series once. The previous version
    # rescanned and reparsed every candle for every M5 decision (quadratic work
    # on a full-year archive); binary search now finds each causal prefix.
    stamps_by_tf = {
        tf: _validated_series(candles_by_timeframe[tf])
        for tf in TIMEFRAME_MINUTES
    }
    replay_started = perf_counter()
    analyzer_elapsed = {plan: 0.0 for plan in PLAN_ANALYZERS}
    # Swing confirmation is causal once two right-hand M5 candles exist.
    # Precompute over the archive once; each decision's breakout-index cutoff
    # below excludes any swing that was not confirmed as of that decision.
    plan_b_swing_cache = _build_plan_b_swing_cache(candles_by_timeframe["M5"])
    # EMA20 is recursive from the original SMA seed. Build its exact value
    # for every prefix once so each decision and each plan reuses the same
    # current/previous M15 and H1 EMA values.
    ema_prefix_cache = {
        tf: ema_prefix_series([c.close for c in candles_by_timeframe[tf]], 20)
        for tf in ("M15", "H1")
    }
    ledgers = {plan: [] for plan in PLAN_ANALYZERS}
    # Restrict iteration to M5 candles whose close/decision timestamp falls
    # inside [start, end). The full archive remains available for causal
    # lookback and precomputed indicators, but bounded quarterly folds no
    # longer invoke all three analyzers for every out-of-window M5 candle.
    m5_stamps = stamps_by_tf["M5"]
    first_m5 = (
        bisect_left(m5_stamps, start.astimezone(timezone.utc) - timedelta(minutes=5))
        if start is not None else 0
    )
    last_m5 = (
        bisect_left(m5_stamps, end.astimezone(timezone.utc) - timedelta(minutes=5))
        if end is not None else len(m5_stamps)
    )
    for m5_index in range(first_m5, last_m5):
        m5_candle = candles_by_timeframe["M5"][m5_index]
        decision_time = _stamp(m5_candle.time) + timedelta(minutes=5)
        sliced = {}
        for tf, minutes in TIMEFRAME_MINUTES.items():
            cutoff = decision_time.astimezone(timezone.utc) - timedelta(minutes=minutes)
            stop = bisect_right(stamps_by_tf[tf], cutoff)
            sliced[tf] = _CandlePrefix(candles_by_timeframe[tf], stop)
        ema_context = {}
        for tf in ("M15", "H1"):
            count = len(sliced[tf])
            series = ema_prefix_cache[tf]
            ema_context[tf] = (
                series[count - 1] if count >= 1 else None,
                series[count - 2] if count >= 2 else None,
            )
        for plan, analyzer in PLAN_ANALYZERS.items():
            analyzer_started = perf_counter()
            if plan == "B" and analyzer is PLAN_ANALYZERS["B"]:
                result = analyzer(
                    sliced, decision_time,
                    _validation_token=_REPLAY_VALIDATION_TOKEN,
                    _precomputed_swings=plan_b_swing_cache,
                    _precomputed_ema=ema_context,
                )
            else:
                result = analyzer(
                    sliced, decision_time,
                    _validation_token=_REPLAY_VALIDATION_TOKEN,
                    _precomputed_ema=ema_context,
                )
            analyzer_elapsed[plan] += perf_counter() - analyzer_started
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
            "status": ("CANDIDATES_FOUND" if candidates else
                       "EVALUATED_NO_CANDIDATES" if rows else "NOT_EVALUATED"),
            "decision_count": len(rows),
            "candidate_count": candidates,
            "status_counts": dict(sorted(counts.items())),
            "reason_counts": dict(sorted(Counter(
                row["reason"] for row in rows if row["reason"]
            ).items())),
            "analyzer_elapsed_seconds": round(analyzer_elapsed[plan], 6),
            "average_analyzer_ms_per_decision": (
                round(1000.0 * analyzer_elapsed[plan] / len(rows), 4) if rows else None
            ),
        }
    return {
        "schema_version": 1,
        "mode": "CAUSAL_PLAN_CANDIDATE_DIAGNOSTIC_ONLY",
        "performance_evaluated": False,
        "live_trading_approved": False,
        "replay_elapsed_seconds": round(perf_counter() - replay_started, 6),
        "summaries": summaries,
        "ledgers": ledgers,
    }



def _plan_performance_summary(trades: list[dict]) -> dict:
    """Summarize only fully closed, non-UNAVAILABLE OHLC paths."""
    closed = [row for row in trades if row["exit"]["status"] in
              ("TP2", "STOP", "TP1_THEN_STOP")]
    unavailable = sum(row["exit"]["status"] == "UNAVAILABLE" for row in trades)
    open_count = sum(row["exit"]["status"] == "OPEN" for row in trades)
    values = [float(row["exit"]["realized_r"]) for row in closed]
    wins = sum(value > 0 for value in values)
    losses = sum(value < 0 for value in values)
    equity = peak = max_drawdown = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    return {
        "status": "EVALUATED" if trades else "NOT_EVALUATED",
        "candidate_count": len(trades),
        "closed_trade_count": len(closed),
        "open_horizon_count": open_count,
        "unavailable_path_count": unavailable,
        "win_count": wins,
        "loss_count": losses,
        "win_rate_pct": round(100.0 * wins / len(closed), 2) if closed else None,
        "expectancy_r": round(sum(values) / len(values), 4) if closed else None,
        "total_realized_r": round(sum(values), 4) if closed else None,
        "max_drawdown_r": round(max_drawdown, 4) if closed else None,
        "performance_interpretable": bool(closed) and unavailable == 0 and open_count == 0,
    }


def run_plan_performance_replay(
    candles_by_timeframe: dict[str, list[Candle]],
    start: datetime | None = None,
    end: datetime | None = None,
    provenance: dict | None = None,
    partial_fraction: float = 0.5,
) -> dict:
    """Run independent Plan A/B/C candidates through the conservative M5 exit model.

    Each candidate is evaluated independently from its own signal candle. This
    is not a portfolio simulation: overlapping signals are not netted, capital
    constraints are not applied, and costs/broker fills are not modelled.
    """
    from friday2_exit_simulation import simulate_exit_path

    if provenance is not None and not isinstance(provenance, dict):
        raise ValueError("provenance must be an object when supplied")
    if (isinstance(partial_fraction, bool)
            or not isinstance(partial_fraction, (int, float))
            or not 0 < partial_fraction < 1):
        raise ValueError("partial_fraction must be strictly between 0 and 1")
    candidate_report = run_plan_candidate_replay(candles_by_timeframe, start, end)
    m5 = candles_by_timeframe["M5"]
    index_by_time = {_stamp(candle.time): index for index, candle in enumerate(m5)}
    provenance_by_tf = (provenance or {}).get("provenance", {})
    if not isinstance(provenance_by_tf, dict):
        raise ValueError("provenance.provenance must be an object")
    plan_trades: dict[str, list[dict]] = {plan: [] for plan in PLAN_ANALYZERS}
    seen: dict[str, set[str]] = {plan: set() for plan in PLAN_ANALYZERS}

    for plan, rows in candidate_report["ledgers"].items():
        for row in rows:
            if row["status"] != "CANDIDATE":
                continue
            result = row["result"]
            signal = result.get("signal") if isinstance(result, dict) else None
            if not isinstance(signal, dict):
                plan_trades[plan].append({
                    "plan": plan, "decision_time": row["decision_time"],
                    "status": "INVALID_SIGNAL", "exit": {
                        "status": "UNAVAILABLE",
                        "reason": "Candidate did not include a validated signal object",
                        "realized_r": 0.0, "events": [],
                    },
                })
                continue
            signal_id = row.get("signal_id")
            if isinstance(signal_id, str) and signal_id in seen[plan]:
                continue
            if isinstance(signal_id, str):
                seen[plan].add(signal_id)
            try:
                signal_stamp = _stamp(signal.get("candle_time"))
                signal_index = index_by_time.get(signal_stamp)
                decision_stamp = _stamp(row["decision_time"])
                if (signal_index is None
                        or signal_stamp + timedelta(minutes=5) != decision_stamp):
                    exit_result = {
                        "status": "UNAVAILABLE",
                        "reason": "Candidate signal candle does not match its causal M5 decision candle",
                        "realized_r": 0.0, "events": [],
                    }
                else:
                    future = m5[signal_index + 1:]
                    if end is not None:
                        cutoff = end.astimezone(timezone.utc)
                        future = [c for c in future
                                  if _stamp(c.time) + timedelta(minutes=5) < cutoff]
                    exit_result = simulate_exit_path(
                        signal, future, partial_fraction=partial_fraction
                    )
            except (AttributeError, TypeError, ValueError) as exc:
                exit_result = {
                    "status": "UNAVAILABLE",
                    "reason": f"Exit simulation rejected candidate: {exc}",
                    "realized_r": 0.0, "events": [],
                }
            plan_trades[plan].append({
                "plan": plan,
                "signal_id": signal_id,
                "decision_time": row["decision_time"],
                "signal": signal,
                "source_provenance": {
                    "M5": provenance_by_tf.get("M5"),
                    "M15": provenance_by_tf.get("M15"),
                    "H1": provenance_by_tf.get("H1"),
                },
                "exit": exit_result,
            })

    summaries = {
        plan: _plan_performance_summary(trades)
        for plan, trades in plan_trades.items()
    }
    return {
        "schema_version": 1,
        "mode": "INDEPENDENT_PLAN_OHLC_EXIT_RESEARCH_ONLY",
        "partial_fraction_assumption": partial_fraction,
        "costs_modelled": False,
        "broker_execution_modelled": False,
        "overlapping_candidates_independently_evaluated": True,
        "portfolio_performance_evaluated": False,
        "live_trading_approved": False,
        "summaries": summaries,
        "trades": plan_trades,
        "candidate_diagnostics": candidate_report["summaries"],
        "candidate_replay_elapsed_seconds": candidate_report["replay_elapsed_seconds"],
        "provenance": provenance or {
            "status": "UNAVAILABLE_NOT_SUPPLIED",
        },
    }
