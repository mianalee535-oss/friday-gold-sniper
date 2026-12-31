"""Free read-only XAUUSD real-time candle adapter using Dukascopy-node."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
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
            candle = {"datetime": datetime.fromtimestamp(
                float(stamp) / 1000.0, tz=timezone.utc
            ).isoformat()}
            for key in ("open", "high", "low", "close"):
                value = row.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise RuntimeError(f"Dukascopy {label} contains invalid {key}")
                candle[key] = value
            normalized.append(candle)
        result[label] = normalized
    return result
