"""Read-only F.R.I.D.A.Y. 2.0 market scanner.

Fetches closed XAU/USD candles, evaluates a deterministic setup, and persists
candidate IDs for deduplication. It never sends messages or places orders.
"""
import json
import os
import sys
from datetime import datetime, timezone

import requests

from friday2_core import analyze_twelvedata_payloads
from friday2_state import load_state, record_signal


API_URL = "https://api.twelvedata.com/time_series"
TIMEFRAMES = {
    "M5": ("5min", 120),
    "M15": ("15min", 120),
    "H1": ("1h", 120),
}


def fetch_timeframe(api_key: str, interval: str, outputsize: int) -> list[dict]:
    response = requests.get(
        API_URL,
        params={
            "symbol": "XAU/USD",
            "interval": interval,
            "outputsize": outputsize,
            "timezone": "UTC",
            "apikey": api_key,
        },
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("status") != "ok":
        message = payload.get("message", "Unexpected Twelve Data response") if isinstance(payload, dict) else "Invalid response"
        raise RuntimeError(f"Twelve Data {interval}: {message}")
    values = payload.get("values")
    if not isinstance(values, list):
        raise RuntimeError(f"Twelve Data {interval}: missing values list")
    return values


def main() -> int:
    api_key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    if not api_key:
        print("WAIT: TWELVEDATA_API_KEY environment variable is not configured.")
        return 2
    state_path = os.environ.get("FRIDAY2_STATE_PATH", ".friday2_signal_history.json")
    try:
        state = load_state(state_path)
        seen_ids = [item["signal_id"] for item in state["seen_signals"]]
        raw = {
            timeframe: fetch_timeframe(api_key, interval, outputsize)
            for timeframe, (interval, outputsize) in TIMEFRAMES.items()
        }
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
    except (requests.RequestException, RuntimeError, ValueError, OSError) as exc:
        print(json.dumps({"status": "WAIT", "reason": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
