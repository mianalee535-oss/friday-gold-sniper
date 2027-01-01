"""Command-line entry point for AURA historical CSV observation replay."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from aura_csv import import_candle_csv
from aura_duka_csv import import_dukascopy_csv
from aura_replay import replay_candles
from aura_replay_recorder import record_replay_observations


def _parser():
    parser = argparse.ArgumentParser(
        description="Run AURA's causal, research-only historical OHLC observation replay.")
    parser.add_argument("--csv", required=True, help="Path to OHLC CSV archive.")
    parser.add_argument("--input-format", choices=("aura", "dukascopy"), default="aura",
                        help="CSV schema; Dukascopy uses UTC Unix-millisecond timestamps.")
    parser.add_argument("--instrument", required=True, help="Exact instrument identifier.")
    parser.add_argument("--interval", required=True, help="Candle interval, e.g. M15.")
    parser.add_argument("--price-side", required=True, choices=("BID", "ASK", "MID"))
    parser.add_argument("--as-of", required=True, help="Timezone-aware ISO-8601 data cutoff.")
    parser.add_argument("--source-id", required=True, help="Evidence-origin identifier.")
    parser.add_argument("--volume-provenance", default="UNAVAILABLE",
                        choices=("TICK", "REAL", "BROKER", "UNAVAILABLE"))
    parser.add_argument("--structure-lookback", type=int, default=20)
    parser.add_argument("--max-gap-seconds", type=int,
                        help="Optional strict inter-candle gap limit; set for the instrument calendar.")
    parser.add_argument("--include-observations", action="store_true",
                        help="Include each per-candle research observation in JSON output.")
    parser.add_argument("--output", help="Optional JSON output path; stdout is used otherwise.")
    parser.add_argument("--ledger", help="Optional JSONL research ledger path for replay observations.")
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        csv_text = Path(args.csv).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError, ValueError) as exc:
        payload = {"state": "UNAVAILABLE", "issues": [f"CSV file could not be read: {exc}"],
                   "research_only": True, "actionable": False}
        return _emit(payload, args.output, 2)
    importer = import_dukascopy_csv if args.input_format == "dukascopy" else import_candle_csv
    imported = importer(
        csv_text, instrument=args.instrument, interval=args.interval,
        price_side=args.price_side, as_of=args.as_of,
        volume_provenance=args.volume_provenance)
    if imported.state != "VERIFIED":
        payload = {"state": "UNAVAILABLE", "issues": list(imported.issues),
                   "rows_read": imported.rows_read,
                   "research_only": True, "actionable": False}
        return _emit(payload, args.output, 2)
    replay = replay_candles(
        imported.candles, instrument=args.instrument, interval=args.interval,
        price_side=args.price_side, data_source_id=args.source_id,
        volume_provenance=args.volume_provenance,
        structure_lookback=args.structure_lookback,
        max_gap_seconds=args.max_gap_seconds)
    counts = Counter(item.verdict.state for item in replay.observations)
    ledger_state = "NOT_CONFIGURED"
    ledger_issues = []
    if args.ledger and replay.state == "VERIFIED":
        recorded = record_replay_observations(
            args.ledger, replay,
            detector_versions={
                "aura_context": "dev", "aura_structure": "dev",
                "aura_momentum": "dev", "aura_reasoning": "dev"},
            market_snapshot={
                "interval": args.interval, "price_side": args.price_side,
                "volume_provenance": args.volume_provenance})
        ledger_state = recorded.state
        ledger_issues = list(recorded.issues)
    payload = {
        "state": replay.state,
        "instrument": replay.instrument,
        "interval": replay.interval,
        "data_source_id": replay.data_source_id,
        "bars_supplied": replay.bars_supplied,
        "warmup_bars": replay.warmup_bars,
        "observations": len(replay.observations),
        "verdict_counts": dict(sorted(counts.items())),
        "reasons": list(replay.reasons),
        "ledger_state": ledger_state,
        "ledger_issues": ledger_issues,
        "research_only": True,
        "actionable": False,
    }
    if args.include_observations:
        payload["observation_details"] = [
            {
                "index": item.index, "close_time": item.close_time,
                "close": item.close, "trend": item.trend,
                "volatility": item.volatility,
                "structure_event": item.structure_event,
                "momentum_direction": item.momentum_direction,
                "verdict_state": item.verdict.state,
                "bias": item.verdict.bias,
                "reasons": list(item.verdict.reasons),
            } for item in replay.observations
        ]
    success = replay.state == "VERIFIED" and ledger_state != "UNAVAILABLE"
    return _emit(payload, args.output, 0 if success else 2)


def _emit(payload, output_path, exit_code) -> int:
    rendered = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
    if output_path:
        try:
            Path(output_path).write_text(rendered + "\n", encoding="utf-8")
        except (OSError, UnicodeError, ValueError) as exc:
            print(json.dumps({"state": "UNAVAILABLE", "issues": [str(exc)]}))
            return 2
    else:
        print(rendered)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
