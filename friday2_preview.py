"""Read-only F.R.I.D.A.Y. 2.0 market scanner.

Fetches recent XAUUSD BID candles from Dukascopy, evaluates a deterministic
setup, and persists candidate IDs. It never sends messages or places orders.
"""
import json
import os
import sys
from datetime import datetime, timezone

import subprocess

from friday2_duka_live import fetch_dukascopy_payloads
from friday2_core import analyze_twelvedata_payloads, parse_closed_candles
from friday2_state import load_state, record_signal
from friday2_monitor import monitor_open_positions


def main() -> int:
    state_path = os.environ.get("FRIDAY2_STATE_PATH", ".friday2_signal_history.json")
    try:
        state = load_state(state_path)
        seen_ids = [item["signal_id"] for item in state["seen_signals"]]
        raw = fetch_dukascopy_payloads()
        scan_time = datetime.now(timezone.utc)
        intervals = {"M5": 5, "M15": 15, "H1": 60}
        # The API may return candles oldest-first. Always calculate freshness
        # from the maximum timestamp, never assume row zero is the newest.
        market_data = {}
        stale = []
        max_age_minutes = {"M5": 20, "M15": 45, "H1": 180}
        for timeframe, minutes in intervals.items():
            closed = parse_closed_candles(raw[timeframe], scan_time, minutes)
            stamps = [
                datetime.fromisoformat(row["datetime"].replace("Z", "+00:00"))
                for row in raw[timeframe]
            ]
            latest = max(stamps) if stamps else None
            age = ((scan_time - latest).total_seconds() / 60.0
                   if latest is not None else None)
            market_data[timeframe] = {
                "raw_candles": len(raw[timeframe]),
                "closed_candles": len(closed),
                "latest_provider_candle": latest.isoformat() if latest else None,
                "latest_age_minutes": round(age, 1) if age is not None else None,
            }
            if age is None or age < 0 or age > max_age_minutes[timeframe]:
                stale.append(timeframe)
        # Never emit a trade candidate from stale higher- or lower-timeframe
        # data. Market closures/holidays must be surfaced as DATA_STALE.
        if stale:
            print(json.dumps({
                "status": "DATA_STALE",
                "reason": "Latest candle exceeds freshness limit for: " + ", ".join(stale),
                "market_data": market_data,
                "freshness_limits_minutes": max_age_minutes,
            }, indent=2, default=str))
            return 1
        position_path = os.environ.get("FRIDAY2_POSITION_STATE_PATH", ".friday2_position_history.json")
        position_monitoring = monitor_open_positions(
            position_path, raw["M5"], scan_time
        )
        result = analyze_twelvedata_payloads(
            raw, scan_time, seen_signal_ids=seen_ids
        )
        result["market_data"] = market_data
        result["position_monitoring"] = position_monitoring
        if result.get("status") == "CANDIDATE":
            result["deduplication"] = record_signal(
                state_path, result["signal_id"]
            )["status"]
        # A zero-candle response is a market-data availability failure, not
        # a valid "no setup" decision. Fail the workflow so it cannot appear
        # healthy while the provider supplies no usable closed candles.
        if (result.get("status") == "WAIT"
                and str(result.get("reason", "")).startswith("Only 0 closed ")):
            result["status"] = "DATA_UNAVAILABLE"
            print(json.dumps(result, indent=2, default=str))
            return 1
        print(json.dumps(result, indent=2, default=str))
        # WAIT/DUPLICATE/EXPIRED are normal scan outcomes, not runner failures.
        return 0 if result.get("status") in {
            "CANDIDATE", "WAIT", "DUPLICATE", "EXPIRED", "REJECTED", "SKIP"
        } else 1
    except (subprocess.SubprocessError, RuntimeError, ValueError, OSError, KeyError, TypeError) as exc:
        # Operational failures must never look like a normal no-setup WAIT.
        print(json.dumps({
            "status": "ERROR",
            "error_type": type(exc).__name__,
            "reason": str(exc),
        }, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
