"""Leakage-aware walk-forward backtest for F.R.I.D.A.Y. 2.0.

Input is a JSON export containing raw Twelve Data-style candle arrays for M5,
M15 and H1. No network calls, orders, or messaging occur here.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from friday2_core import Candle, analyze_xauusd_setup, evaluate_trade_path, summarize_backtest_results


INTERVALS = {"M5": 5, "M15": 15, "H1": 60}


def _stamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Candle timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def _parse_dataset(data: dict) -> dict[str, list[Candle]]:
    if not isinstance(data, dict):
        raise ValueError("Dataset root must be a JSON object")
    parsed = {}
    for timeframe, minutes in INTERVALS.items():
        rows = data.get(timeframe)
        if not isinstance(rows, list):
            raise ValueError(f"Dataset is missing {timeframe} candle list")
        candles = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"{timeframe} contains a non-object candle")
            stamp = _stamp(row["datetime"])
            raw_values = [row[key] for key in ("open", "high", "low", "close")]
            # JSON booleans are Python ints; reject them before float()
            # so malformed true/false prices cannot become 1.0/0.0.
            if any(isinstance(value, bool) for value in raw_values):
                raise ValueError(f"{timeframe} contains boolean OHLC prices")
            values = [float(value) for value in raw_values]
            o, h, low, close = values
            if any(v <= 0 or not (float("-inf") < v < float("inf")) for v in values):
                raise ValueError(f"{timeframe} contains invalid OHLC prices")
            if low > min(o, close) or h < max(o, close) or low > h:
                raise ValueError(f"{timeframe} contains inconsistent OHLC values")
            candles.append(Candle(stamp.isoformat(), o, h, low, close))
        candles.sort(key=lambda c: c.time)
        if len({c.time for c in candles}) != len(candles):
            raise ValueError(f"{timeframe} contains duplicate candle timestamps")
        parsed[timeframe] = candles
    return parsed


def _apply_cost_model(outcome: dict, risk_points: float, cost_points: float) -> dict:
    """Deduct an assumed round-trip cost, expressed in XAUUSD price points."""
    if (not isinstance(cost_points, (int, float)) or isinstance(cost_points, bool)
            or not float("-inf") < cost_points < float("inf") or cost_points < 0):
        raise ValueError("cost_points must be a finite non-negative number")
    if (not isinstance(risk_points, (int, float)) or isinstance(risk_points, bool)
            or not float("-inf") < risk_points < float("inf") or risk_points <= 0):
        raise ValueError("risk_points must be a finite positive number")
    adjusted = dict(outcome)
    gross = adjusted.get("realized_r")
    if adjusted.get("status") in {"STOP", "TP1_THEN_STOP", "TP2"}:
        if not isinstance(gross, (int, float)) or isinstance(gross, bool) or not float("-inf") < gross < float("inf"):
            raise ValueError("Trade outcome has invalid realized_r")
        cost_r = cost_points / risk_points
        adjusted["gross_realized_r"] = round(float(gross), 4)
        adjusted["cost_r"] = round(cost_r, 4)
        adjusted["realized_r"] = round(float(gross) - cost_r, 4)
    return adjusted


def walk_forward_backtest(candles_by_timeframe: dict[str, list[Candle]],
                          lookahead_m5: int = 48,
                          warmup_m5: int = 120,
                          max_stop_points: float = 11.0,
                          cost_points: float = 0.0,
                          decision_start_time: datetime | None = None,
                          decision_end_time: datetime | None = None) -> dict:
    """Evaluate each M5 close using only fully closed data available then.

    Higher-timeframe candles are admitted only when their own close time is
    <= the M5 decision time. Future M5 bars are reserved solely for exits.
    A new candidate is not opened while a previous simulated trade is active.
    """
    if not isinstance(lookahead_m5, int) or isinstance(lookahead_m5, bool) or lookahead_m5 < 1:
        raise ValueError("lookahead_m5 must be a positive integer")
    if not isinstance(warmup_m5, int) or isinstance(warmup_m5, bool) or warmup_m5 < 21:
        raise ValueError("warmup_m5 must be an integer >= 21")
    if (not isinstance(cost_points, (int, float)) or isinstance(cost_points, bool)
            or not float("-inf") < cost_points < float("inf") or cost_points < 0):
        raise ValueError("cost_points must be a finite non-negative number")
    if set(candles_by_timeframe) != set(INTERVALS):
        raise ValueError("M5, M15 and H1 candle lists are required")
    for label, bound in (("decision_start_time", decision_start_time),
                         ("decision_end_time", decision_end_time)):
        if bound is not None and (
                not isinstance(bound, datetime) or bound.tzinfo is None
                or bound.utcoffset() is None):
            raise ValueError(f"{label} must be timezone-aware")
    start_utc = decision_start_time.astimezone(timezone.utc) if decision_start_time else None
    end_utc = decision_end_time.astimezone(timezone.utc) if decision_end_time else None
    if start_utc and end_utc and start_utc >= end_utc:
        raise ValueError("decision_start_time must be before decision_end_time")
    # Normalize and validate ordering once. Binary search is only correct
    # for strictly chronological candle arrays, so reject unordered inputs.
    candle_times = {
        tf: [_stamp(candle.time) for candle in candles_by_timeframe[tf]]
        for tf in INTERVALS
    }
    for tf, stamps in candle_times.items():
        if any(left >= right for left, right in zip(stamps, stamps[1:])):
            raise ValueError(f"{tf} candles must be strictly chronological")
    m5 = candles_by_timeframe["M5"]
    higher = {tf: candles_by_timeframe[tf] for tf in ("M15", "H1")}
    # Precompute UTC starts once and use binary search for each decision.
    # This preserves the close-time cutoff while avoiding a full scan of all
    # higher-timeframe history at every M5 bar.
    higher_times = {tf: candle_times[tf] for tf in ("M15", "H1")}
    results, candidates = [], 0
    next_available_index = warmup_m5 - 1
    for index in range(warmup_m5 - 1, len(m5) - 1):
        decision_time = candle_times["M5"][index] + timedelta(minutes=5)
        if start_utc and decision_time < start_utc:
            continue
        if end_utc and decision_time >= end_utc:
            break
        history = {"M5": m5[max(0, index - warmup_m5 + 1):index + 1]}
        for tf, minutes in (("M15", 15), ("H1", 60)):
            latest_closed_start = decision_time - timedelta(minutes=minutes)
            end_index = bisect_right(higher_times[tf], latest_closed_start)
            start_index = max(0, end_index - warmup_m5)
            history[tf] = higher[tf][start_index:end_index]
        if any(len(history[tf]) < 21 for tf in INTERVALS):
            continue
        decision = analyze_xauusd_setup(
            history, decision_time, max_stop_points=max_stop_points
        )
        if decision.get("status") != "CANDIDATE":
            continue
        # Keep evaluating all decisions inside the requested window, but do
        # not open overlapping candidates while the prior exit horizon is active.
        if index < next_available_index:
            continue
        candidates += 1
        signal = decision["signal"]
        future = m5[index + 1:index + 1 + lookahead_m5]
        outcome = evaluate_trade_path(
            signal["direction"], signal["entry"], signal["stop"],
            signal["target1"], signal["target2"], future,
        )
        outcome = _apply_cost_model(
            outcome, abs(signal["entry"] - signal["stop"]), cost_points
        )
        trigger = decision.get("trigger") or {}
        outcome.update({
            "signal_time": m5[index].time,
            "direction": signal["direction"],
            "trigger_kind": trigger.get("kind", "UNKNOWN"),
            "trigger_level": trigger.get("level"),
            "signal_hour_utc": candle_times["M5"][index].hour,
            "entry": signal["entry"],
            "stop": signal["stop"],
            "target1": signal["target1"],
            "target2": signal["target2"],
        })
        results.append(outcome)
        # Avoid overlapping trades; OPEN trades consume their full test window.
        next_available_index = index + 1 + lookahead_m5
    summary = summarize_backtest_results(results)

    def assess_sample(summary):
        """Label sample size; small groups must not drive strategy changes."""
        count = summary.get("closed_trades", 0)
        summary["sample_size_assessment"] = (
            "VERY_SMALL" if count < 10
            else "SMALL" if count < 30
            else "MODERATE" if count < 100
            else "LARGER_BUT_NOT_CONCLUSIVE"
        )
        summary["minimum_trades_for_comparison"] = 30
        return summary

    def grouped_performance(key):
        groups = {}
        for item in results:
            label = str(item.get(key, "UNKNOWN"))
            groups.setdefault(label, []).append(item)
        return {
            label: assess_sample(summarize_backtest_results(items))
            for label, items in sorted(groups.items())
        }

    # Recalculate a fixed cost grid from each trade's gross R and actual
    # simulated stop distance. This avoids rerunning the strategy and makes
    # the fragility of a small edge visible in every report.
    cost_sensitivity = []
    for scenario_cost in (0.0, 0.05, 0.10, 0.20, 0.30, 0.50):
        scenario_results = []
        for item in results:
            if item.get("status") not in {"STOP", "TP1_THEN_STOP", "TP2"}:
                continue
            gross = item.get("gross_realized_r", item.get("realized_r"))
            risk_points = abs(float(item["entry"]) - float(item["stop"]))
            adjusted = dict(item)
            adjusted["realized_r"] = round(float(gross) - scenario_cost / risk_points, 4)
            scenario_results.append(adjusted)
        scenario_summary = summarize_backtest_results(scenario_results)
        cost_sensitivity.append({
            "round_trip_cost_points": scenario_cost,
            "closed_trades": scenario_summary.get("closed_trades", 0),
            "expectancy_r": scenario_summary.get("expectancy_r"),
            "total_r": scenario_summary.get("total_r"),
            "max_drawdown_r": scenario_summary.get("max_drawdown_r"),
        })

    # Calendar breakdowns expose regime drift without changing or tuning
    # the strategy. Labels are derived from the actual signal timestamp.
    month_groups = {}
    weekday_groups = {}
    for item in results:
        signal_stamp = _stamp(item["signal_time"])
        month_groups.setdefault(signal_stamp.strftime("%Y-%m"), []).append(item)
        weekday_groups.setdefault(signal_stamp.strftime("%A"), []).append(item)
    performance_by_month = {
        label: assess_sample(summarize_backtest_results(items))
        for label, items in sorted(month_groups.items())
    }
    performance_by_weekday_utc = {
        label: assess_sample(summarize_backtest_results(items))
        for label, items in sorted(weekday_groups.items())
    }

    assess_sample(summary)
    summary.update({
        "performance_by_trigger": grouped_performance("trigger_kind"),
        "cost_sensitivity": cost_sensitivity,
        "performance_by_utc_hour": grouped_performance("signal_hour_utc"),
        "performance_by_month": performance_by_month,
        "performance_by_weekday_utc": performance_by_weekday_utc,
        "candidate_count": candidates,
        "tested_trades": len(results),
        "open_or_unresolved": sum(1 for item in results if item["status"] == "OPEN"),
        "lookahead_m5": lookahead_m5,
        "warmup_m5": warmup_m5,
        "assumed_round_trip_cost_points": cost_points,
        "method": "walk-forward; closed candles only; stop-first same-candle assumption; net R after configured cost",
        "results": results,
    })
    # A successful computation is not evidence that the strategy is profitable.
    # Keep execution status separate from the measured performance assessment.
    summary["strategy_assessment"] = (
        "NO_EVIDENCE" if summary.get("closed_trades", 0) == 0
        else "POSITIVE_NET_EXPECTANCY_AFTER_ASSUMED_COSTS"
        if summary.get("expectancy_r", 0) > 0
        else "NEGATIVE_NET_EXPECTANCY_AFTER_ASSUMED_COSTS"
    )
    summary["live_trading_approved"] = False
    return summary



def quarterly_walk_forward_backtest(candles_by_timeframe: dict[str, list[Candle]],
                                    year: int = 2026,
                                    lookahead_m5: int = 48,
                                    warmup_m5: int = 120,
                                    max_stop_points: float = 11.0,
                                    cost_points: float = 0.0) -> dict:
    """Run four fixed-parameter chronological quarter holdouts.

    Each quarter is evaluated only inside its own date window. M5 warmup
    candles may precede the quarter, while no timeframe may contain candles
    at or beyond that quarter's exclusive end. No parameter fitting occurs.
    """
    if not isinstance(year, int) or isinstance(year, bool) or year < 1970 or year > 9998:
        raise ValueError("year must be an integer from 1970 through 9998")
    if not isinstance(warmup_m5, int) or isinstance(warmup_m5, bool) or warmup_m5 < 21:
        raise ValueError("warmup_m5 must be an integer >= 21")
    if not isinstance(lookahead_m5, int) or isinstance(lookahead_m5, bool) or lookahead_m5 < 1:
        raise ValueError("lookahead_m5 must be a positive integer")
    if set(candles_by_timeframe) != set(INTERVALS):
        raise ValueError("M5, M15 and H1 candle lists are required")

    all_times = {
        tf: [_stamp(c.time) for c in candles_by_timeframe[tf]]
        for tf in INTERVALS
    }
    for tf, stamps in all_times.items():
        if any(a >= b for a, b in zip(stamps, stamps[1:])):
            raise ValueError(f"{tf} candles must be strictly chronological")

    fold_specs = (("Q1", 1, 4), ("Q2", 4, 7), ("Q3", 7, 10), ("Q4", 10, 13))
    folds = []
    for label, start_month, end_month in fold_specs:
        start = datetime(year, start_month, 1, tzinfo=timezone.utc)
        end = (datetime(year + 1, 1, 1, tzinfo=timezone.utc)
               if end_month == 13 else datetime(year, end_month, 1, tzinfo=timezone.utc))
        m5_start = bisect_left(all_times["M5"], start)
        m5_end = bisect_left(all_times["M5"], end)
        slice_start = max(0, m5_start - warmup_m5 + 1)
        # Keep post-window M5 candles available only to the exit evaluator.
        # Decision generation is independently bounded by start/end below;
        # M15/H1 slicing remains close-time as-of inside walk_forward_backtest.
        fold_data = {
            "M5": candles_by_timeframe["M5"][slice_start:],
            "M15": candles_by_timeframe["M15"],
            "H1": candles_by_timeframe["H1"],
        }
        report = walk_forward_backtest(
            fold_data, lookahead_m5=lookahead_m5, warmup_m5=warmup_m5,
            max_stop_points=max_stop_points, cost_points=cost_points,
            decision_start_time=start, decision_end_time=end,
        )
        for result in report.get("results", []):
            signal_stamp = _stamp(result["signal_time"])
            if not start <= signal_stamp < end:
                raise ValueError(f"{label} produced a signal outside its evaluation window")
        folds.append({
            "fold": label,
            "window_start_utc": start.isoformat(),
            "window_end_exclusive_utc": end.isoformat(),
            "m5_bars_available_for_exit_simulation": len(fold_data["M5"]),
            "m5_warmup_bars_before_window": m5_start - slice_start,
            "evaluation_candidates": report.get("candidate_count", 0),
            "tested_trades": report.get("tested_trades", 0),
            "closed_trades": report.get("closed_trades", 0),
            "open_or_unresolved": report.get("open_or_unresolved", 0),
            "win_rate_pct": report.get("win_rate_pct"),
            "expectancy_r": report.get("expectancy_r"),
            "total_r": report.get("total_r"),
            "max_drawdown_r": report.get("max_drawdown_r"),
            "sample_size_assessment": report.get("sample_size_assessment"),
            "strategy_assessment": report.get("strategy_assessment"),
            "cost_sensitivity": report.get("cost_sensitivity", []),
        })
    return {
        "year": year,
        "method": "four chronological quarter holdouts; fixed parameters; no in-sample tuning; each fold excludes future candles",
        "parameters": {
            "lookahead_m5": lookahead_m5,
            "warmup_m5": warmup_m5,
            "max_stop_points": max_stop_points,
            "assumed_round_trip_cost_points": cost_points,
        },
        "folds": folds,
        "live_trading_approved": False,
        "interpretation": "Research diagnostics only. Small fold samples are inconclusive; BID-only data and unverified execution costs do not establish broker performance.",
    }

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", help="JSON file with M5, M15 and H1 raw candle arrays")
    parser.add_argument("--lookahead-m5", type=int, default=48)
    parser.add_argument("--quarterly-report", help="Optional JSON path for fixed-parameter quarterly holdout diagnostics")
    parser.add_argument("--fold-year", type=int, default=2026)
    parser.add_argument("--warmup-m5", type=int, default=120)
    parser.add_argument(
        "--cost-points", type=float, default=0.0,
        help="Assumed total round-trip spread/slippage cost in XAUUSD price points (default: 0)",
    )
    args = parser.parse_args()
    try:
        raw = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
        candles = _parse_dataset(raw)
        report = walk_forward_backtest(
            candles, lookahead_m5=args.lookahead_m5, warmup_m5=args.warmup_m5,
            cost_points=args.cost_points,
        )
        if args.quarterly_report:
            folds = quarterly_walk_forward_backtest(
                candles, year=args.fold_year, lookahead_m5=args.lookahead_m5,
                warmup_m5=args.warmup_m5, cost_points=args.cost_points,
            )
            Path(args.quarterly_report).write_text(json.dumps(folds, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
