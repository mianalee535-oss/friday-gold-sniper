"""Free read-only XAUUSD real-time candle adapter using Dukascopy-node."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path


def fetch_dukascopy_payloads(now: datetime | None = None,
                             runner=subprocess.run) -> dict[str, list[dict]]:
    """Fetch latest BID candles; core independently excludes forming candles."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    script = Path(__file__).with_name("friday2_duka_live.mjs")
    completed = runner(
        ["node", str(script)], check=True, capture_output=True,
        text=True, timeout=240,
    )
    try:
        payload = json.loads(completed.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Dukascopy returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Dukascopy response must be an object")
    result = {}
    seen_timestamps = {}
    for label in ("M5", "M15", "H1"):
        rows = payload.get(label)
        if not isinstance(rows, list) or not rows:
            raise RuntimeError(f"Dukascopy {label} returned no candles")
        normalized = []
        for row in rows:
            if not isinstance(row, dict):
                raise RuntimeError(f"Dukascopy {label} contains a malformed candle")
            stamp = row.get("timestamp")
            if isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
                raise RuntimeError(f"Dukascopy {label} contains an invalid timestamp")
            try:
                candle_time = datetime.fromtimestamp(
                    float(stamp) / 1000.0, tz=timezone.utc
                )
            except (OverflowError, OSError, ValueError) as exc:
                raise RuntimeError(f"Dukascopy {label} contains an out-of-range timestamp") from exc
            # Provider candle starts cannot be materially in the future. A
            # one-minute tolerance allows small runner/provider clock skew.
            if candle_time > now.astimezone(timezone.utc).replace(microsecond=0) + timedelta(minutes=1):
                raise RuntimeError(f"Dukascopy {label} contains a future candle timestamp")
            candle = {"datetime": candle_time.isoformat()}
            for key in ("open", "high", "low", "close"):
                value = row.get(key)
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not float("-inf") < value < float("inf") or value <= 0):
                    raise RuntimeError(f"Dukascopy {label} contains invalid {key}")
                candle[key] = value
            if (candle["low"] > min(candle["open"], candle["close"])
                    or candle["high"] < max(candle["open"], candle["close"])
                    or candle["low"] > candle["high"]):
                raise RuntimeError(f"Dukascopy {label} contains inconsistent OHLC values")
            normalized.append(candle)
        stamps = [row["datetime"] for row in normalized]
        if len(stamps) != len(set(stamps)):
            raise RuntimeError(f"Dukascopy {label} contains duplicate candle timestamps")
        result[label] = normalized
    return result
