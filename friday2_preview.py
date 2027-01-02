"""Read-only F.R.I.D.A.Y. 2.0 market scanner.

Fetches recent XAUUSD BID candles from Dukascopy, evaluates a deterministic
setup, and persists candidate IDs. It never sends messages or places orders.
"""
import json
from dataclasses import asdict
import os
import sys
from datetime import datetime, timezone

import subprocess

from friday2_duka_live import fetch_dukascopy_payloads
from friday2_core import analyze_twelvedata_payloads, parse_closed_candles, atr
from friday2_state import load_state, record_signal
from friday2_audit_ledger import append_scan_record, default_ledger_path
from friday2_monitor import monitor_open_positions
from friday2_timeframes import build_h4_context, coordinate_h4_with_setup
from friday2_regime import classify_multi_timeframe_regime
from friday2_plans import analyze_plan_a_setup, analyze_plan_b_setup, analyze_plan_c_setup
from friday2_chaos import assess_market_chaos
from friday2_traps import detect_trap
from friday2_arbitration import arbitrate_candidates
from friday2_global_risk import assess_global_risk
from friday2_news import fetch_economic_news
from friday2_jaal import analyze_jaal_control


def _emit_result(result: dict, exit_code: int, persist: bool = True) -> int:
    """Persist the complete decision before emitting the same JSON to stdout."""
    result.setdefault("scan_time", datetime.now(timezone.utc).isoformat())
    result["research_classification"] = {
        "status": "RESEARCH_ONLY",
        "actionable": False,
        "reason": "Session and news gates are not both independently attested",
    }
    if persist:
        metadata = {
            "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            "github_run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "github_ref": os.environ.get("GITHUB_REF"),
            "github_sha": os.environ.get("GITHUB_SHA"),
            "source": "friday2_preview",
        }
        append_scan_record(default_ledger_path(), result, metadata)
    print(json.dumps(result, indent=2, default=str))
    return exit_code


def main() -> int:
    state_path = os.environ.get("FRIDAY2_STATE_PATH", ".friday2_signal_history.json")
    try:
        state = load_state(state_path)
        seen_ids = [item["signal_id"] for item in state["seen_signals"]]
        raw = fetch_dukascopy_payloads()
        scan_time = datetime.now(timezone.utc)
        intervals = {"M5": 5, "M15": 15, "H1": 60, "H4": 240}
        market_data = {}
        closed_by_timeframe = {}
        stale = []
        unavailable = []
        max_age_minutes = {"M5": 20, "M15": 45, "H1": 180, "H4": 600}
        for timeframe, minutes in intervals.items():
            closed = parse_closed_candles(raw[timeframe], scan_time, minutes)
            closed_by_timeframe[timeframe] = closed
            latest = (
                datetime.fromisoformat(closed[-1].time.replace("Z", "+00:00"))
                if closed else None
            )
            age = ((scan_time - latest).total_seconds() / 60.0
                   if latest is not None else None)
            market_data[timeframe] = {
                "raw_candles": len(raw[timeframe]),
                "closed_candles": len(closed),
                "latest_closed_candle": latest.isoformat() if latest else None,
                "latest_age_minutes": round(age, 1) if age is not None else None,
            }
            if age is None or age < 0 or not closed:
                unavailable.append(timeframe)
            elif age > max_age_minutes[timeframe]:
                stale.append(timeframe)
        if unavailable:
            return _emit_result({
                "status": "DATA_UNAVAILABLE",
                "reason": "No valid closed candles available for: " + ", ".join(unavailable),
                "market_data": market_data,
                "freshness_limits_minutes": max_age_minutes,
            }, 1)
        if stale:
            return _emit_result({
                "status": "DATA_STALE",
                "reason": "Latest candle exceeds freshness limit for: " + ", ".join(stale),
                "market_data": market_data,
                "freshness_limits_minutes": max_age_minutes,
                "entry_blocked": True,
            }, 0)
        market_regime = classify_multi_timeframe_regime(closed_by_timeframe)
        m5_closed_for_chaos = parse_closed_candles(raw["M5"], scan_time, intervals["M5"])
        chaos_shield = assess_market_chaos(m5_closed_for_chaos)
        trap_diagnostics = detect_trap(m5_closed_for_chaos, atr(m5_closed_for_chaos) or 0)
        h4_candles = parse_closed_candles(raw["H4"], scan_time, intervals["H4"])
        h4_context = build_h4_context(h4_candles)
        position_path = os.environ.get("FRIDAY2_POSITION_STATE_PATH", ".friday2_position_history.json")
        position_monitoring = monitor_open_positions(
            position_path, raw["M5"], scan_time
        )
        result = analyze_twelvedata_payloads(
            raw, scan_time, seen_signal_ids=seen_ids
        )
        result["market_data"] = market_data
        result["market_regime_intelligence"] = asdict(market_regime)
        result["chaos_shield"] = chaos_shield
        result["trap_diagnostics"] = trap_diagnostics
        result["higher_timeframe_context"] = {"H4": h4_context}
        result["multi_timeframe_coordination"] = coordinate_h4_with_setup(result, h4_context)
        plan_a_candles = {
            tf: parse_closed_candles(raw[tf], scan_time, intervals[tf])
            for tf in ("M5", "M15", "H1")
        }
        result["plan_a_analysis"] = analyze_plan_a_setup(
            plan_a_candles, scan_time, seen_signal_ids=seen_ids
        )
        result["plan_b_analysis"] = analyze_plan_b_setup(
            plan_a_candles, scan_time, seen_signal_ids=seen_ids
        )
        # Plan C raw detector is reported separately until MTF/risk integration is complete.
        result["plan_c_analysis"] = analyze_plan_c_setup(
            plan_a_candles, scan_time, seen_signal_ids=seen_ids
        )
        # Independent two-sided Jaal Control research engine. Its candidates
        # remain non-actionable and are preserved in the full audit ledger.
        result["jaal_control_analysis"] = analyze_jaal_control(plan_a_candles)
        result["position_monitoring"] = position_monitoring
        # Cross-plan arbitration runs before signal persistence. Multiple
        # simultaneous candidates are rejected until a priority model is
        # calibrated with historical evidence.
        arbitration = arbitrate_candidates({
            "baseline": result,
            "plan_a": result["plan_a_analysis"],
            "plan_b": result["plan_b_analysis"],
            "plan_c": result["plan_c_analysis"],
        })
        result["cross_plan_arbitration"] = arbitration
        if arbitration.get("status") == "NO_TRADE":
            result["status"] = "NO_TRADE"
            result["reason"] = "CROSS_PLAN_ARBITRATION: " + arbitration["reason"]
            for plan_key in ("plan_a_analysis", "plan_b_analysis", "plan_c_analysis"):
                plan_result = result.get(plan_key, {})
                if plan_result.get("status") == "CANDIDATE":
                    plan_result["status"] = "NO_TRADE"
                    plan_result["reason"] = result["reason"]
        # New entries fail closed whenever the volatility shield is triggered
        # or cannot be evaluated. Existing position monitoring remains active.
        if chaos_shield.get("status") != "CLEAR":
            blocked = []
            if result.get("status") == "CANDIDATE":
                result["status"] = "NO_TRADE"
                result["reason"] = "CHAOS_SHIELD: " + chaos_shield.get("reason", "Market conditions unavailable")
                blocked.append("baseline")
            for plan_key in ("plan_a_analysis", "plan_b_analysis", "plan_c_analysis"):
                plan_result = result.get(plan_key, {})
                if plan_result.get("status") == "CANDIDATE":
                    plan_result["status"] = "NO_TRADE"
                    plan_result["reason"] = "CHAOS_SHIELD: " + chaos_shield.get("reason", "Market conditions unavailable")
                    blocked.append(plan_result.get("plan", plan_key))
            result["chaos_shield"]["blocked_candidates"] = blocked
        # A confirmed trap blocks all fresh entries for this scan; it is a
        # conservative diagnostic until directional arbitration is implemented.
        if trap_diagnostics.get("entry_block"):
            blocked = []
            if result.get("status") == "CANDIDATE":
                result["status"] = "NO_TRADE"
                result["reason"] = "TRAP_WARNING: " + trap_diagnostics.get("reason", "Trap detected")
                blocked.append("baseline")
            for plan_key in ("plan_a_analysis", "plan_b_analysis", "plan_c_analysis"):
                plan_result = result.get(plan_key, {})
                if plan_result.get("status") == "CANDIDATE":
                    plan_result["status"] = "NO_TRADE"
                    plan_result["reason"] = "TRAP_WARNING: " + trap_diagnostics.get("reason", "Trap detected")
                    blocked.append(plan_result.get("plan", plan_key))
            result["trap_diagnostics"]["blocked_candidates"] = blocked
        # Fetch the free USD high-impact calendar. Any provider error or stale
        # clock returns UNAVAILABLE and therefore blocks fresh entries.
        news_context = fetch_economic_news(scan_time)
        result["economic_news"] = news_context
        # Broker-specific XAUUSD session hours are not yet verified. Keep that
        # dimension UNAVAILABLE; a clear news feed alone must never authorize entry.
        global_risk = assess_global_risk(
            scan_time,
            session_status="UNAVAILABLE",
            news_status=news_context.get("status", "UNAVAILABLE"),
            news_checked_at=news_context.get("news_checked_at"),
        )
        result["global_risk"] = global_risk
        if not global_risk.get("allow_new_entries"):
            blocked = []
            if result.get("status") == "CANDIDATE":
                result["status"] = "NO_TRADE"
                result["reason"] = "GLOBAL_RISK: " + global_risk["reason"]
                blocked.append("baseline")
            for plan_key in ("plan_a_analysis", "plan_b_analysis", "plan_c_analysis"):
                plan_result = result.get(plan_key, {})
                if plan_result.get("status") == "CANDIDATE":
                    plan_result["status"] = "NO_TRADE"
                    plan_result["reason"] = "GLOBAL_RISK: " + global_risk["reason"]
                    blocked.append(plan_result.get("plan", plan_key))
            result["global_risk"]["blocked_candidates"] = blocked
        if result.get("status") == "CANDIDATE":
            result["deduplication"] = record_signal(
                state_path, result["signal_id"]
            )["status"]
        # Persist independent strategy candidates as well as baseline signals.
        # Shared IDs intentionally deduplicate across plans.
        for plan_key in ("plan_a_analysis", "plan_b_analysis", "plan_c_analysis"):
            plan_result = result.get(plan_key, {})
            if plan_result.get("status") == "CANDIDATE" and plan_result.get("signal_id"):
                dedup = record_signal(state_path, plan_result["signal_id"])
                plan_result["deduplication"] = dedup["status"]
                if dedup["status"] == "DUPLICATE":
                    plan_result["status"] = "DUPLICATE"
                    plan_result["reason"] = (
                        "Signal identity was already recorded by another plan or prior scan"
                    )
        if (result.get("status") == "WAIT"
                and str(result.get("reason", "")).startswith("Only 0 closed ")):
            result["status"] = "DATA_UNAVAILABLE"
            return _emit_result(result, 1)
        exit_code = 0 if result.get("status") in {
            "CANDIDATE", "WAIT", "DUPLICATE", "EXPIRED", "REJECTED", "SKIP", "NO_TRADE"
        } else 1
        return _emit_result(result, exit_code)
    except (subprocess.SubprocessError, RuntimeError, ValueError, OSError, KeyError, TypeError) as exc:
        reason = str(exc)
        # CalledProcessError.__str__ omits captured provider output. Preserve
        # stderr/stdout so preview diagnostics expose the actionable cause.
        if isinstance(exc, subprocess.CalledProcessError):
            details = []
            for stream_name in ("stderr", "stdout"):
                stream_value = getattr(exc, stream_name, None)
                if stream_value:
                    details.append(f"{stream_name}: {stream_value}")
            if details:
                reason = reason + " | " + " | ".join(details)
        error_result = {
            "status": "ERROR",
            "error_type": type(exc).__name__,
            "reason": reason,
        }
        # If the ledger itself failed, avoid recursively attempting to append
        # another record; stdout still preserves the failure for the run log.
        try:
            return _emit_result(error_result, 1, persist=True)
        except Exception:
            # If the ledger itself is unreadable/unwritable, preserve the
            # original scanner error on stdout without recursive persistence.
            return _emit_result(error_result, 1, persist=False)


if __name__ == "__main__":
    sys.exit(main())
