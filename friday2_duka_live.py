"""Free read-only XAUUSD BID candle adapter using Dukascopy-node M1 data."""
from __future__ import annotations

import json
import math
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _finite_number(value) -> bool:
    """Return whether a JSON numeric value is finite without int overflow."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, TypeError, ValueError):
        return False


def _normalize_minute_rows(rows: list, now: datetime) -> list[dict]:
    """Validate ordered M1 source rows before any timeframe aggregation."""
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("Dukascopy M1 returned no candles")
    normalized = []
    previous_ms = None
    for row in rows:
        if not isinstance(row, dict):
            raise RuntimeError("Dukascopy M1 contains a malformed candle")
        stamp = row.get("timestamp")
        if not _finite_number(stamp) or not float(stamp).is_integer():
            raise RuntimeError("Dukascopy M1 contains an invalid timestamp")
        stamp_ms = int(stamp)
        if stamp_ms % 60_000:
            raise RuntimeError("Dukascopy M1 timestamp is not aligned to a minute")
        if previous_ms is not None and stamp_ms <= previous_ms:
            reason = "duplicate" if stamp_ms == previous_ms else "out-of-order"
            raise RuntimeError(f"Dukascopy M1 contains {reason} candle timestamps")
        previous_ms = stamp_ms
        try:
            candle_time = datetime.fromtimestamp(stamp_ms / 1000.0, tz=timezone.utc)
        except (OverflowError, OSError, ValueError) as exc:
            raise RuntimeError("Dukascopy M1 contains an out-of-range timestamp") from exc
        try:
            utc_now = now.astimezone(timezone.utc)
        except (OverflowError, ValueError) as exc:
            raise ValueError("now cannot be normalized to UTC") from exc
        if candle_time > utc_now + timedelta(minutes=1):
            raise RuntimeError("Dukascopy M1 contains a future candle timestamp")
        candle = {"timestamp_ms": stamp_ms, "datetime": candle_time.isoformat()}
        for key in ("open", "high", "low", "close"):
            value = row.get(key)
            if not _finite_number(value) or value <= 0:
                raise RuntimeError(f"Dukascopy M1 contains invalid {key}")
            candle[key] = float(value)
        if (candle["low"] > min(candle["open"], candle["close"])
                or candle["high"] < max(candle["open"], candle["close"])
                or candle["low"] > candle["high"]):
            raise RuntimeError("Dukascopy M1 contains inconsistent OHLC values")
        normalized.append(candle)
    return normalized


def _aggregate_minutes(rows: list[dict], minutes: int, label: str) -> list[dict]:
    """Build only complete, UTC-aligned bars; never fill missing minutes."""
    span_ms = minutes * 60_000
    groups = defaultdict(list)
    for row in rows:
        bucket_ms = (row["timestamp_ms"] // span_ms) * span_ms
        groups[bucket_ms].append(row)
    result = []
    for bucket_ms in sorted(groups):
        group = groups[bucket_ms]
        expected = [bucket_ms + offset * 60_000 for offset in range(minutes)]
        if len(group) != minutes or [item["timestamp_ms"] for item in group] != expected:
            continue
        candle_time = datetime.fromtimestamp(bucket_ms / 1000.0, tz=timezone.utc)
        result.append({
            "datetime": candle_time.isoformat(),
            "open": group[0]["open"],
            "high": max(item["high"] for item in group),
            "low": min(item["low"] for item in group),
            "close": group[-1]["close"],
        })
    if not result:
        raise RuntimeError(
            f"Dukascopy {label} has no complete candles from validated M1 data"
        )
    return result


def fetch_dukascopy_payloads(now: datetime | None = None,
                             runner=subprocess.run) -> dict[str, list[dict]]:
    """Fetch M1 BID history and causally aggregate complete M5/M15/H1/H4 bars."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    script = Path(__file__).with_name("friday2_duka_live.mjs")
    try:
        completed = runner(
            ["node", str(script)], check=True, capture_output=True,
            text=True, timeout=240,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        detail = detail[-1200:] if detail else "No stderr/stdout was provided"
        raise RuntimeError(
            f"Dukascopy Node client failed (exit {exc.returncode}): {detail}"
        ) from exc
    try:
        payload = json.loads(completed.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Dukascopy returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Dukascopy response must be an object")
    minute_rows = _normalize_minute_rows(payload.get("M1"), now)
    return {
        "M5": _aggregate_minutes(minute_rows, 5, "M5"),
        "M15": _aggregate_minutes(minute_rows, 15, "M15"),
        "H1": _aggregate_minutes(minute_rows, 60, "H1"),
        "H4": _aggregate_minutes(minute_rows, 240, "H4"),
    }
