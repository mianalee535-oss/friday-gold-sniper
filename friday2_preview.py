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
from friday2_core import analyze_twelvedata_payloads
from friday2_state import load_state, record_signal


def main() -> int:
    state_path = os.environ.get("FRIDAY2_STATE_PATH", ".friday2_signal_history.json")
    try:
        state = load_state(state_path)
        seen_ids = [item["signal_id"] for item in state["seen_signals"]]
        raw = fetch_dukascopy_payloads()
        result = analyze_twelvedata_payloads(
            raw, datetime.now(timezone.utc), seen_signal_ids=seen_ids
        )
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
        print(json.dumps({"status": "WAIT", "reason": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
