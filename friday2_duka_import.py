"""Convert Dukascopy-node XAUUSD JSON candles to the F.R.I.D.A.Y. backtest schema."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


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
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{timeframe} candle has invalid {key}")
            candle[key] = value
        converted.append(candle)
    converted.sort(key=lambda item: item["datetime"])
    if not converted:
        raise ValueError(f"{timeframe} download returned no candles")
    return converted


def convert_files(m5_path: str, m15_path: str, h1_path: str) -> dict:
    result = {}
    for timeframe, path in (("M5", m5_path), ("M15", m15_path), ("H1", h1_path)):
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
        result[timeframe] = convert_rows(rows, timeframe)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--m5", required=True)
    parser.add_argument("--m15", required=True)
    parser.add_argument("--h1", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        payload = convert_files(args.m5, args.m15, args.h1)
        Path(args.output).write_text(json.dumps(payload), encoding="utf-8")
        print(json.dumps({tf: len(rows) for tf, rows in payload.items()}, indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError, OverflowError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
