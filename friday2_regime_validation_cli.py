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


def summarize_multitimeframe_alignment(results):
    """Compare directional context only at timestamps shared by every timeframe."""
    unavailable = [timeframe for timeframe, result in results.items()
                   if result.get("status") != "READY"]
    if unavailable:
        return {"status": "UNAVAILABLE",
                "reason": "One or more timeframe validations are unavailable.",
                "unavailable_timeframes": unavailable}
    available = {
        timeframe: {
            sample["decision_time"]: sample["predicted_direction"]
            for sample in result.get("samples", [])
        }
        for timeframe, result in results.items()
    }
    if len(available) < 2:
        return {"status": "UNAVAILABLE", "reason": "At least two validated timeframes are required."}
    common = set.intersection(*(set(items) for items in available.values()))
    conflicts = aligned = neutral = 0
    for stamp in common:
        directions = {items[stamp] for items in available.values()}
        directional = directions - {"NEUTRAL"}
        if len(directional) > 1:
            conflicts += 1
        elif not directional:
            neutral += 1
        else:
            aligned += 1
    return {
        "status": "READY" if common else "INSUFFICIENT_OVERLAP",
        "shared_decision_timestamps": len(common),
        "aligned_direction_count": aligned,
        "conflict_count": conflicts,
        "neutral_count": neutral,
        "conflict_rate": round(conflicts / len(common), 6) if common else None,
        "method": "Exact shared decision timestamps only; no forward-fill or resampling.",
        "research_only": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON with M5/M15/H1/H4 arrays")
    parser.add_argument("--output", required=True, help="JSON report destination")
    parser.add_argument("--horizon", type=int, default=12)
    parser.add_argument("--warmup", type=int, default=60)
    parser.add_argument("--step", type=int, default=1)
    parser.add_argument("--max-gap-seconds", type=float)
    parser.add_argument("--holdout-from", help="Optional timezone-aware ISO timestamp for a temporal holdout")
    parser.add_argument("--holdout-to", help="Optional timezone-aware ISO timestamp ending the holdout")
    args = parser.parse_args()
    try:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        archives = parse_archives(payload)
        results = {
            timeframe: validate_market_regime(
                candles, timeframe, horizon=args.horizon,
                warmup=args.warmup, step=args.step,
                max_gap_seconds=args.max_gap_seconds)
            for timeframe, candles in sorted(archives.items())
        }
        holdout = ({
            timeframe: validate_market_regime(
                candles, timeframe, horizon=args.horizon,
                warmup=args.warmup, step=args.step,
                max_gap_seconds=args.max_gap_seconds,
                start_after=args.holdout_from, end_before=args.holdout_to)
            for timeframe, candles in sorted(archives.items())
        } if args.holdout_from or args.holdout_to else None)
        report = {
            "schema_version": 1,
            "instrument": payload.get("instrument", "UNSPECIFIED"),
            "source_id": payload.get("source_id", "UNSPECIFIED"),
            "price_side": payload.get("price_side", "UNSPECIFIED"),
            "results": results,
            "multitimeframe_alignment": summarize_multitimeframe_alignment(results),
            "temporal_holdout": holdout,
            "multitimeframe_holdout_alignment": (
                summarize_multitimeframe_alignment(holdout) if holdout else None),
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
