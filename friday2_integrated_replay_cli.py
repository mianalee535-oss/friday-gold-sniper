"""Run bounded quarterly samples through the actual integrated replay engines.

Historical news/session evidence is deliberately UNAVAILABLE, so the global
risk gate must block every new entry. This is an integration diagnostic, not
a performance backtest or broker execution simulation.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from friday2_integrated_replay import run_integrated_replay
from friday2_replay_data import load_replay_dataset


# These are the exact recent-history limits used by friday2_duka_live.mjs.
LIVE_HISTORY_LIMITS = {"M5": 180, "M15": 180, "H1": 120, "H4": 120}


def run_quarter_samples(candles_by_timeframe: dict, year: int = 2026,
                        days_per_quarter: int = 1) -> dict:
    if not isinstance(year, int) or isinstance(year, bool) or not 1970 <= year <= 9998:
        raise ValueError("year must be an integer from 1970 through 9998")
    if (not isinstance(days_per_quarter, int) or isinstance(days_per_quarter, bool)
            or not 1 <= days_per_quarter <= 7):
        raise ValueError("days_per_quarter must be an integer from 1 through 7")

    reports = []
    for label, month in (("Q1", 1), ("Q2", 4), ("Q3", 7), ("Q4", 10)):
        start = datetime(year, month, 1, tzinfo=timezone.utc)
        end = start + timedelta(days=days_per_quarter)

        def archived_context_is_unavailable(_decision_time):
            # No historical session/news archive has been attested. Do not
            # substitute today's context or infer CLEAR from missing records.
            return {
                "session_status": "UNAVAILABLE",
                "news_status": "UNAVAILABLE",
            }

        replay = run_integrated_replay(
            candles_by_timeframe,
            historical_context_provider=archived_context_is_unavailable,
            start_time=start,
            end_time=end - timedelta(microseconds=1),
            max_history=LIVE_HISTORY_LIMITS,
        )
        if replay.get("eligible_decision_count") != 0:
            raise RuntimeError(
                f"{label} unexpectedly allowed entries without archived session/news evidence"
            )

        global_status = Counter()
        chaos_status = Counter()
        trap_status = Counter()
        h4_bias = Counter()
        plan_status = {key: Counter() for key in ("baseline", "plan_a", "plan_b", "plan_c")}
        for decision in replay.get("decisions", []):
            result = decision.get("result", {})
            global_status[str(result.get("global_risk", {}).get("status", "MISSING"))] += 1
            chaos_status[str(result.get("chaos_shield", {}).get("status", "MISSING"))] += 1
            trap_status[str(result.get("trap_diagnostics", {}).get("status", "MISSING"))] += 1
            h4_bias[str(result.get("h4_context", {}).get("bias", "MISSING"))] += 1
            for plan in plan_status:
                plan_status[plan][str(result.get("plans", {}).get(plan, {}).get("status", "MISSING"))] += 1

        reports.append({
            "fold": label,
            "window_start_utc": start.isoformat(),
            "window_end_exclusive_utc": end.isoformat(),
            "decision_count": replay.get("decision_count", 0),
            "eligible_decision_count": replay.get("eligible_decision_count", 0),
            "blocked_or_no_candidate_count": replay.get("blocked_or_no_candidate_count", 0),
            "global_risk_status_counts": dict(global_status),
            "chaos_status_counts": dict(chaos_status),
            "trap_status_counts": dict(trap_status),
            "h4_bias_counts_informational_only": dict(h4_bias),
            "post_gate_plan_status_counts": {k: dict(v) for k, v in plan_status.items()},
            "exit_signal_count": replay.get("exit_simulation", {}).get("signal_count", 0),
            "execution_simulation": replay.get("execution_simulation"),
            "historical_context": "UNAVAILABLE: archived broker session and news evidence not supplied",
            "live_trading_approved": False,
        })

    return {
        "status": "INTEGRATED_ENGINE_DIAGNOSTIC_COMPLETED",
        "year": year,
        "days_per_quarter": days_per_quarter,
        "history_limits": dict(LIVE_HISTORY_LIMITS),
        "method": "Actual baseline + Plan A/B/C + H4 + CHAOS + trap + arbitration + global-risk engines; one bounded sample at each quarter start",
        "folds": reports,
        "live_trading_approved": False,
        "interpretation": (
            "This confirms deterministic engine wiring and fail-closed handling only. "
            "It is not a full-year replay, strategy performance test, or broker execution simulation."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="Strict schema-v1 XAUUSD replay archive")
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--days", type=int, default=1,
                        help="Sample days at the start of each quarter (1-7)")
    parser.add_argument("--output", default="integrated-replay-diagnostic.json")
    args = parser.parse_args()
    try:
        candles, provenance = load_replay_dataset(args.archive)
        report = run_quarter_samples(candles, args.year, args.days)
        report["archive_provenance"] = provenance["provenance"]
        report["archive_coverage"] = provenance["coverage"]
        report["session_interpretation"] = provenance["session_interpretation"]
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps({
            "status": report["status"],
            "year": report["year"],
            "folds": report["folds"],
            "live_trading_approved": False,
        }, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
