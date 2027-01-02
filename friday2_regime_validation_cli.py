"""Run the research-only regime validation lab on an existing candle JSON export."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from friday2_core import Candle
from friday2_regime_validation import validate_market_regime


TIMEFRAMES = {"M5", "M15", "H1", "H4"}


def parse_archives(payload):
    if not isinstance(payload, dict):
        raise ValueError("Input root must be a JSON object.")
    result = {}
    for timeframe in sorted(TIMEFRAMES.intersection(payload)):
        rows = payload[timeframe]
        if not isinstance(rows, list):
            raise ValueError(f"{timeframe} must be a candle array.")
        candles = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"{timeframe} contains a non-object candle.")
            stamp = datetime.fromisoformat(str(row["datetime"]).replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError(f"{timeframe} timestamps must be timezone-aware.")
            raw = [row[key] for key in ("open", "high", "low", "close")]
            if any(isinstance(value, bool) for value in raw):
                raise ValueError(f"{timeframe} contains boolean OHLC.")
            values = [float(value) for value in raw]
            candles.append(Candle(stamp.astimezone(timezone.utc).isoformat(), *values))
        result[timeframe] = candles
    if not result:
        raise ValueError("No supported timeframe arrays found (M5/M15/H1/H4).")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON with M5/M15/H1/H4 arrays")
    parser.add_argument("--output", required=True, help="JSON report destination")
    parser.add_argument("--horizon", type=int, default=12)
    parser.add_argument("--warmup", type=int, default=60)
    parser.add_argument("--step", type=int, default=1)
    parser.add_argument("--max-gap-seconds", type=float)
    args = parser.parse_args()
    try:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        archives = parse_archives(payload)
        report = {
            "schema_version": 1,
            "instrument": payload.get("instrument", "UNSPECIFIED"),
            "source_id": payload.get("source_id", "UNSPECIFIED"),
            "price_side": payload.get("price_side", "UNSPECIFIED"),
            "results": {
                timeframe: validate_market_regime(
                    candles, timeframe, horizon=args.horizon,
                    warmup=args.warmup, step=args.step,
                    max_gap_seconds=args.max_gap_seconds)
                for timeframe, candles in sorted(archives.items())
            },
            "research_only": True,
            "not_a_trade_backtest": True,
        }
        output = Path(args.output)
        output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        print(json.dumps({
            "status": "COMPLETE",
            "output": str(output),
            "timeframes": {
                timeframe: {
                    "status": result["status"],
                    "sample_count": result.get("sample_count", 0),
                }
                for timeframe, result in report["results"].items()
            },
            "research_only": True,
        }, indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
