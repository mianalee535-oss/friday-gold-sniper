"""Strict, provenance-aware loader for archived F.R.I.D.A.Y. replay candles.

No network access, timestamp repair, sorting, gap filling or session inference.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from friday2_core import Candle
from friday2_replay import INTERVAL_MINUTES, audit_candle_coverage, _validated_times


REQUIRED_TIMEFRAMES = ("M5", "M15", "H1", "H4")
SCHEMA_VERSION = 1


def _utc_iso(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be valid ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat()


def parse_replay_dataset(payload: dict) -> tuple[dict[str, list[Candle]], dict]:
    """Parse schema-v1 JSON; each timeframe carries independent provenance."""
    if not isinstance(payload, dict):
        raise ValueError("Replay dataset root must be an object")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported or missing replay schema_version")
    instrument = payload.get("instrument")
    if instrument != "XAUUSD":
        raise ValueError("Dataset instrument must be explicitly XAUUSD")
    series = payload.get("timeframes")
    if not isinstance(series, dict) or set(series) != set(REQUIRED_TIMEFRAMES):
        raise ValueError("Dataset must contain exactly M5, M15, H1 and H4 series")

    parsed: dict[str, list[Candle]] = {}
    provenance: dict[str, dict] = {}
    for timeframe in REQUIRED_TIMEFRAMES:
        block = series[timeframe]
        if not isinstance(block, dict):
            raise ValueError(f"{timeframe} series must be an object")
        source_id = block.get("source_id")
        price_side = block.get("price_side")
        interval = block.get("interval_minutes")
        rows = block.get("candles")
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError(f"{timeframe} source_id is required")
        if price_side not in ("BID", "ASK", "MID", "UNKNOWN"):
            raise ValueError(f"{timeframe} price_side is invalid")
        if price_side == "UNKNOWN":
            raise ValueError(f"{timeframe} price_side UNKNOWN is not replay-eligible")
        if isinstance(interval, bool) or interval != INTERVAL_MINUTES[timeframe]:
            raise ValueError(f"{timeframe} interval_minutes does not match timeframe")
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"{timeframe} candles must be a non-empty list")

        candles = []
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError(f"{timeframe} candle {index} must be an object")
            stamp = _utc_iso(row.get("datetime"), f"{timeframe} candle {index} datetime")
            values = []
            for key in ("open", "high", "low", "close"):
                value = row.get(key)
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not float("-inf") < value < float("inf") or value <= 0):
                    raise ValueError(f"{timeframe} candle {index} has invalid {key}")
                values.append(float(value))
            o, h, low, close = values
            if low > min(o, close) or h < max(o, close) or low > h:
                raise ValueError(f"{timeframe} candle {index} has inconsistent OHLC")
            candles.append(Candle(stamp, o, h, low, close))
        _validated_times(candles, timeframe)
        parsed[timeframe] = candles
        provenance[timeframe] = {
            "source_id": source_id.strip(),
            "price_side": price_side,
            "interval_minutes": interval,
            "candle_count": len(candles),
            "first_candle_start": candles[0].time,
            "last_candle_start": candles[-1].time,
        }

    coverage = audit_candle_coverage(parsed)
    return parsed, {
        "schema_version": SCHEMA_VERSION,
        "instrument": instrument,
        "provenance": provenance,
        "coverage": coverage,
        "session_interpretation": "NOT_ASSESSED: provider instrument calendar is not attested",
        "execution_price_validation": (
            "NOT_ESTABLISHED: source provenance is recorded, but broker-equivalent "
            "quotes, spreads, commissions and fills are not established"
        ),
        "live_trading_approved": False,
    }


def load_replay_dataset(path: str | Path) -> tuple[dict[str, list[Candle]], dict]:
    """Read and strictly parse a local JSON archive; never downloads data."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("Replay dataset is not valid JSON") from exc
    return parse_replay_dataset(payload)
