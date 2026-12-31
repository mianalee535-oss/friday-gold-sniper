"""Free read-only XAUUSD market-data adapter using Dukascopy's latest candles.

The provider's latest candle may still be forming; the core parser independently
filters it using candle close time before analysis.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

TIMEFRAMES = {
    "M5": ("m5", 36),
    "M15": ("m15", 72),
    "H1": ("h1", 240),
}


def fetch_dukascopy_payloads(now: datetime | None = None,
                             runner=subprocess.run) -> dict[str, list[dict]]:
    """Download recent BID candles for each timeframe using the free CLI."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    result = {}
    with tempfile.TemporaryDirectory(prefix="friday2-duka-") as directory:
        for label, (timeframe, hours) in TIMEFRAMES.items():
            start = (now.astimezone(timezone.utc) - timedelta(hours=hours))
            from_arg = start.strftime("%Y-%m-%dT%H:%M:%SZ")
            output = Path(directory) / f"{label.lower()}.json"
            command = [
                "npx", "--yes", "dukascopy-node@1.52.0",
                "-i", "xauusd", "-from", from_arg, "-to", "now",
                "-t", timeframe, "-f", "json", "-p", "bid",
                "-dir", directory, "-fn", label.lower(),
                "--retries", "3", "--batch-pause", "1000",
            ]
            completed = runner(command, check=True, capture_output=True,
                               text=True, timeout=240)
            if not output.is_file():
                raise RuntimeError(
                    f"Dukascopy {label} download did not create its output file"
                )
            try:
                rows = json.loads(output.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"Dukascopy {label} returned invalid JSON") from exc
            if not isinstance(rows, list) or not rows:
                raise RuntimeError(f"Dukascopy {label} returned no candles")
            result[label] = [
                {"datetime": datetime.fromtimestamp(
                    float(row["timestamp"]) / 1000, tz=timezone.utc
                ).isoformat(), "open": row["open"], "high": row["high"],
                    "low": row["low"], "close": row["close"]}
                for row in rows
            ]
    return result
