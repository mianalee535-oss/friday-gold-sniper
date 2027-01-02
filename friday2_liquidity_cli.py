"""CLI for the research-only liquidity/structure intelligence engine."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from math import isfinite

from friday2_core import Candle
from friday2_liquidity_intelligence import analyze_liquidity_structure


MAX_INPUT_BYTES = 20 * 1024 * 1024
MAX_CANDLES_PER_TIMEFRAME = 100_000
TIMEFRAMES = {"M5", "M15", "H1", "H4"}


def load_archive(path: str) -> dict:
    source = Path(path)
    if source.stat().st_size > MAX_INPUT_BYTES:
        raise ValueError("Input archive exceeds 20 MB limit.")
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not payload:
        raise ValueError("Archive must be an object keyed by M5/M15/H1/H4.")
    result = {}
    for timeframe, rows in payload.items():
        if timeframe not in TIMEFRAMES:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        if not isinstance(rows, list) or len(rows) > MAX_CANDLES_PER_TIMEFRAME:
            raise ValueError(f"{timeframe} candle list is invalid or too large.")
        candles = []
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or set(row) != {"time", "open", "high", "low", "close"}:
                raise ValueError(f"{timeframe}[{index}] has an invalid schema.")
            stamp = row["time"]
            prices = [row[k] for k in ("open", "high", "low", "close")]
            if not isinstance(stamp, str):
                raise ValueError(f"{timeframe}[{index}] timestamp must be a string.")
            for value in prices:
                if (not isinstance(value, (int, float)) or isinstance(value, bool)):
                    raise ValueError(f"{timeframe}[{index}] contains a non-numeric price.")
                try:
                    valid = isfinite(value) and value > 0
                except (OverflowError, TypeError, ValueError):
                    valid = False
                if not valid:
                    raise ValueError(f"{timeframe}[{index}] contains an invalid price.")
            candles.append(Candle(stamp, *[float(x) for x in prices]))
        result[timeframe] = candles
    return result


def atomic_write(path: str, payload: dict) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", dir=str(destination.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Canonical closed-candle JSON archive")
    parser.add_argument("--output", required=True, help="Output JSON path")
    args = parser.parse_args(argv)
    try:
        archive = load_archive(args.input)
        result = analyze_liquidity_structure(archive)
        if result.get("status") != "READY":
            raise ValueError(result.get("reason", "Analysis unavailable."))
        atomic_write(args.output, result)
        print(json.dumps({"status": result["status"], "timeframes": sorted(result["timeframes"]),
                          "research_only": True, "actionable": False}))
        return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "UNAVAILABLE", "research_only": True,
                          "actionable": False, "reason": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
