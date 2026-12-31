"""Convert Dukascopy-node XAUUSD JSON candles to F.R.I.D.A.Y. archives."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


INTERVALS = {"M5": 5, "M15": 15, "H1": 60, "H4": 240}
SOURCE_DEFAULT = "dukascopy-node@1.52.0:XAUUSD:BID"


def convert_rows(rows: list[dict], timeframe: str) -> list[dict]:
    if not isinstance(rows, list):
        raise ValueError(f"{timeframe} input must be a JSON array")
    converted = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"{timeframe} contains a non-object candle")
        stamp = row.get("timestamp")
        if isinstance(stamp, bool):
            raise ValueError(f"{timeframe} contains an invalid timestamp")
        if isinstance(stamp, (int, float)):
            if not float("-inf") < float(stamp) < float("inf"):
                raise ValueError(f"{timeframe} contains an invalid timestamp")
            parsed = datetime.fromtimestamp(float(stamp) / 1000.0, tz=timezone.utc)
        elif isinstance(stamp, str):
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError(f"{timeframe} timestamps must include a timezone")
            parsed = parsed.astimezone(timezone.utc)
        else:
            raise ValueError(f"{timeframe} candle is missing a valid timestamp")
        iso = parsed.isoformat()
        if iso in seen:
            raise ValueError(f"{timeframe} contains duplicate timestamps")
        seen.add(iso)
        candle = {"datetime": iso}
        for key in ("open", "high", "low", "close"):
            value = row.get(key)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not float("-inf") < value < float("inf") or value <= 0):
                raise ValueError(f"{timeframe} candle has invalid {key}")
            candle[key] = value
        if (candle["low"] > min(candle["open"], candle["close"])
                or candle["high"] < max(candle["open"], candle["close"])
                or candle["low"] > candle["high"]):
            raise ValueError(f"{timeframe} candle has inconsistent OHLC")
        converted.append(candle)
    converted.sort(key=lambda item: item["datetime"])
    if not converted:
        raise ValueError(f"{timeframe} download returned no candles")
    return converted


def convert_files(m5_path: str, m15_path: str, h1_path: str,
                  h4_path: str | None = None) -> dict:
    paths = {"M5": m5_path, "M15": m15_path, "H1": h1_path}
    if h4_path is not None:
        paths["H4"] = h4_path
    return {
        timeframe: convert_rows(
            json.loads(Path(path).read_text(encoding="utf-8")), timeframe
        )
        for timeframe, path in paths.items()
    }


def build_replay_archive(series: dict, source_id: str = SOURCE_DEFAULT,
                         price_side: str = "BID") -> dict:
    """Wrap four verified intervals with explicit source and price-side metadata."""
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("source_id must be a non-empty string")
    if price_side not in ("BID", "ASK", "MID"):
        raise ValueError("price_side must be BID, ASK or MID")
    if not isinstance(series, dict) or set(series) != set(INTERVALS):
        raise ValueError("Replay archive requires exactly M5, M15, H1 and H4")
    timeframes = {}
    for timeframe, interval in INTERVALS.items():
        rows = series[timeframe]
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"{timeframe} replay series must be non-empty")
        timeframes[timeframe] = {
            "source_id": source_id.strip(),
            "price_side": price_side,
            "interval_minutes": interval,
            "candles": rows,
        }
    return {
        "schema_version": 1,
        "instrument": "XAUUSD",
        "timeframes": timeframes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--m5", required=True)
    parser.add_argument("--m15", required=True)
    parser.add_argument("--h1", required=True)
    parser.add_argument("--h4")
    parser.add_argument("--output", required=True)
    parser.add_argument("--replay-output")
    parser.add_argument("--source-id", default=SOURCE_DEFAULT)
    parser.add_argument("--price-side", choices=("BID", "ASK", "MID"), default="BID")
    args = parser.parse_args()
    try:
        payload = convert_files(args.m5, args.m15, args.h1, args.h4)
        Path(args.output).write_text(json.dumps(payload), encoding="utf-8")
        if args.replay_output:
            if args.h4 is None:
                raise ValueError("--h4 is required when --replay-output is requested")
            archive = build_replay_archive(payload, args.source_id, args.price_side)
            Path(args.replay_output).write_text(json.dumps(archive), encoding="utf-8")
        print(json.dumps({tf: len(rows) for tf, rows in payload.items()}, indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError, OverflowError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
