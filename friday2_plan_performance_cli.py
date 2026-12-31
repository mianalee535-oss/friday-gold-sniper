"""Bounded, plan-separated OHLC exit replay over four quarterly archive samples.

This is a research diagnostic, not a full-year holdout or portfolio/broker
simulation. Missing session calendars and broker costs remain unattested.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from friday2_plan_replay import run_plan_performance_replay
from friday2_replay_data import load_replay_dataset


def run_quarter_plan_samples(candles_by_timeframe: dict, provenance: dict,
                             year: int = 2026, days_per_quarter: int = 1,
                             partial_fraction: float = 0.5) -> dict:
    if not isinstance(year, int) or isinstance(year, bool) or not 1970 <= year <= 9998:
        raise ValueError("year must be an integer from 1970 through 9998")
    if (not isinstance(days_per_quarter, int) or isinstance(days_per_quarter, bool)
            or not 1 <= days_per_quarter <= 7):
        raise ValueError("days_per_quarter must be an integer from 1 through 7")
    if not isinstance(provenance, dict) or not isinstance(provenance.get("provenance"), dict):
        raise ValueError("validated archive provenance is required")
    for tf in ("M5", "M15", "H1"):
        block = provenance["provenance"].get(tf)
        if not isinstance(block, dict) or not block.get("source_id") or block.get("price_side") not in ("BID", "ASK", "MID"):
            raise ValueError(f"{tf} source provenance is missing or invalid")

    folds = []
    for label, month in (("Q1", 1), ("Q2", 4), ("Q3", 7), ("Q4", 10)):
        start = datetime(year, month, 1, tzinfo=timezone.utc)
        end = start + timedelta(days=days_per_quarter)
        # The replay receives the complete validated archive so analyzers have
        # their causal lookback. Candidate decisions are restricted to this
        # sample window; exit paths cannot use candles after its end.
        report = run_plan_performance_replay(
            candles_by_timeframe, start=start, end=end,
            provenance=provenance, partial_fraction=partial_fraction,
        )
        folds.append({
            "fold": label,
            "window_start_utc": start.isoformat(),
            "window_end_exclusive_utc": end.isoformat(),
            "plans": report["summaries"],
            "trade_ledgers": report["trades"],
            "candidate_diagnostics": report["candidate_diagnostics"],
            # Candidate replay timings are measured separately from exit
            # simulation and archive download. Keep per-plan values so later
            # runs can compare the same bounded folds on different code heads.
            "candidate_replay_elapsed_seconds": report.get("candidate_replay_elapsed_seconds"),
            "candidate_analyzer_timing": {
                plan: {
                    "analyzer_elapsed_seconds": values.get("analyzer_elapsed_seconds"),
                    "average_analyzer_ms_per_decision": values.get("average_analyzer_ms_per_decision"),
                    "decision_count": values.get("decision_count"),
                }
                for plan, values in report["candidate_diagnostics"].items()
                if isinstance(values, dict)
            },
            "partial_fraction_assumption": partial_fraction,
            "costs_modelled": False,
            "broker_execution_modelled": False,
            "portfolio_performance_evaluated": False,
            "live_trading_approved": False,
        })

    return {
        "status": "PLAN_SEPARATED_QUARTER_SAMPLES_COMPLETED",
        "year": year,
        "days_per_quarter": days_per_quarter,
        "method": (
            "Independent Plan A/B/C candidates and conservative M5 OHLC exits; "
            "bounded sample at each quarter start; no cross-plan netting"
        ),
        "archive_provenance": provenance["provenance"],
        "archive_coverage": provenance.get("coverage"),
        "session_interpretation": provenance.get("session_interpretation", "UNAVAILABLE"),
        "folds": folds,
        "full_year_evaluation": False,
        "portfolio_performance_evaluated": False,
        "costs_modelled": False,
        "broker_execution_modelled": False,
        "live_trading_approved": False,
        "interpretation": (
            "Bounded diagnostic samples only, not full-year quarterly holdouts or "
            "evidence of durable strategy edge. OPEN/UNAVAILABLE paths are not closed trades. "
            "The 50% TP1 partial fraction is a research assumption, not broker-attested."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="Strict schema-v1 XAUUSD replay archive")
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--partial-fraction", type=float, default=0.5)
    parser.add_argument("--output", default="plan-separated-replay.json")
    args = parser.parse_args()
    try:
        candles, provenance = load_replay_dataset(args.archive)
        report = run_quarter_plan_samples(
            candles, provenance, args.year, args.days, args.partial_fraction
        )
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({
            "status": report["status"],
            "year": report["year"],
            "days_per_quarter": report["days_per_quarter"],
            "folds": report["folds"],
            "full_year_evaluation": False,
            "live_trading_approved": False,
        }, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
