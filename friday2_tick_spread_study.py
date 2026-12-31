"""Research-only spread summary from paired Dukascopy XAUUSD tick quotes."""
from __future__ import annotations

import argparse
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric")
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be finite and positive")
    return value


def _quantile(values, q):
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def analyze_tick_spreads(payload, date_from: date | None = None,
                         date_to_exclusive: date | None = None) -> dict:
    if not isinstance(payload, list) or not payload:
        raise ValueError("Tick payload must be a non-empty JSON array")
    spreads = []
    spreads_by_date = {}
    previous_timestamp = None
    first_timestamp = last_timestamp = None
    for index, row in enumerate(payload):
        if not isinstance(row, dict):
            raise ValueError(f"Tick row {index} must be an object")
        timestamp = row.get("timestamp")
        if (isinstance(timestamp, bool) or not isinstance(timestamp, (int, float))
                or not math.isfinite(float(timestamp)) or int(timestamp) != timestamp
                or timestamp <= 0):
            raise ValueError(f"Tick row {index} has invalid millisecond timestamp")
        timestamp = int(timestamp)
        if previous_timestamp is not None and timestamp <= previous_timestamp:
            raise ValueError("Tick timestamps must be strictly chronological and unique")
        stamp = datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc)
        if date_from is not None and stamp.date() < date_from:
            raise ValueError("Tick timestamp precedes requested start date")
        if date_to_exclusive is not None and stamp.date() >= date_to_exclusive:
            raise ValueError("Tick timestamp reaches or exceeds exclusive end date")
        bid = _number(row.get("bidPrice"), f"Tick row {index} bidPrice")
        ask = _number(row.get("askPrice"), f"Tick row {index} askPrice")
        if ask < bid:
            raise ValueError(f"Tick row {index} askPrice is below bidPrice")
        spread = ask - bid
        spreads.append(spread)
        spreads_by_date.setdefault(stamp.date().isoformat(), []).append(spread)
        first_timestamp = timestamp if first_timestamp is None else first_timestamp
        last_timestamp = timestamp
        previous_timestamp = timestamp

    return {
        "schema_version": 1,
        "instrument": "XAUUSD",
        "source": "dukascopy-node@1.52.0",
        "price_data": "PAIRED_BID_ASK_TICKS",
        "tick_count": len(spreads),
        "first_tick_utc": datetime.fromtimestamp(first_timestamp / 1000, tz=timezone.utc).isoformat(),
        "last_tick_utc": datetime.fromtimestamp(last_timestamp / 1000, tz=timezone.utc).isoformat(),
        "observed_span_seconds": round((last_timestamp - first_timestamp) / 1000, 3),
        "observed_utc_dates": sorted({
            datetime.fromtimestamp(int(row["timestamp"]) / 1000, tz=timezone.utc).date().isoformat()
            for row in payload
        }),
        "time_window_coverage": "OBSERVED_SPAN_ONLY_NOT_SESSION_ATTESTED",
        "spread_price_points": {
            "mean": round(sum(spreads) / len(spreads), 6),
            "median": round(_quantile(spreads, 0.50), 6),
            "p90": round(_quantile(spreads, 0.90), 6),
            "p95": round(_quantile(spreads, 0.95), 6),
            "p99": round(_quantile(spreads, 0.99), 6),
            "maximum": round(max(spreads), 6),
        },
        "daily_spread_price_points": {
            day: {
                "tick_count": len(values),
                "mean": round(sum(values) / len(values), 6),
                "median": round(_quantile(values, 0.50), 6),
                "p95": round(_quantile(values, 0.95), 6),
                "p99": round(_quantile(values, 0.99), 6),
                "maximum": round(max(values), 6),
            }
            for day, values in sorted(spreads_by_date.items())
        },
        "scope": {
            "feed_spread_only": True,
            "broker_equivalence_attested": False,
            "commission_slippage_financing_modelled": False,
            "strategy_costs_applied": False,
            "live_trading_approved": False,
            "session_completeness_attested": False,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticks", type=Path)
    parser.add_argument("--from-date", type=date.fromisoformat, required=True)
    parser.add_argument("--to-date-exclusive", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.from_date >= args.to_date_exclusive:
        raise SystemExit("--from-date must precede --to-date-exclusive")
    try:
        payload = json.loads(args.ticks.read_text(encoding="utf-8"))
        report = analyze_tick_spreads(payload, args.from_date, args.to_date_exclusive)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise SystemExit(f"Tick spread study failed closed: {exc}") from exc
    report["requested_from_utc"] = args.from_date.isoformat()
    report["requested_to_exclusive_utc"] = args.to_date_exclusive.isoformat()
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
