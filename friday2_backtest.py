"""Leakage-aware walk-forward backtest for F.R.I.D.A.Y. 2.0.

Input is a JSON export containing raw Twelve Data-style candle arrays for M5,
M15 and H1. No network calls, orders, or messaging occur here.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from friday2_core import Candle, analyze_xauusd_setup, evaluate_trade_path, summarize_backtest_results


INTERVALS = {"M5": 5, "M15": 15, "H1": 60}


def _stamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Candle timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def _parse_dataset(data: dict) -> dict[str, list[Candle]]:
    if not isinstance(data, dict):
        raise ValueError("Dataset root must be a JSON object")
    parsed = {}
    for timeframe, minutes in INTERVALS.items():
        rows = data.get(timeframe)
        if not isinstance(rows, list):
            raise ValueError(f"Dataset is missing {timeframe} candle list")
        candles = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"{timeframe} contains a non-object candle")
            stamp = _stamp(row["datetime"])
            values = [float(row[key]) for key in ("open", "high", "low", "close")]
            o, h, low, close = values
            if any(v <= 0 or not (float("-inf") < v < float("inf")) for v in values):
                raise ValueError(f"{timeframe} contains invalid OHLC prices")
            if low > min(o, close) or h < max(o, close) or low > h:
                raise ValueError(f"{timeframe} contains inconsistent OHLC values")
            candles.append(Candle(stamp.isoformat(), o, h, low, close))
        candles.sort(key=lambda c: c.time)
        if len({c.time for c in candles}) != len(candles):
            raise ValueError(f"{timeframe} contains duplicate candle timestamps")
        parsed[timeframe] = candles
    return parsed


def walk_forward_backtest(candles_by_timeframe: dict[str, list[Candle]],
                          lookahead_m5: int = 48,
                          warmup_m5: int = 120,
                          max_stop_points: float = 11.0) -> dict:
    """Evaluate each M5 close using only fully closed data available then.

    Higher-timeframe candles are admitted only when their own close time is
    <= the M5 decision time. Future M5 bars are reserved solely for exits.
    A new candidate is not opened while a previous simulated trade is active.
    """
    if not isinstance(lookahead_m5, int) or isinstance(lookahead_m5, bool) or lookahead_m5 < 1:
        raise ValueError("lookahead_m5 must be a positive integer")
    if not isinstance(warmup_m5, int) or isinstance(warmup_m5, bool) or warmup_m5 < 21:
        raise ValueError("warmup_m5 must be an integer >= 21")
    if set(candles_by_timeframe) != set(INTERVALS):
        raise ValueError("M5, M15 and H1 candle lists are required")
    m5 = candles_by_timeframe["M5"]
    higher = {tf: candles_by_timeframe[tf] for tf in ("M15", "H1")}
    results, candidates = [], 0
    next_available_index = warmup_m5
    for index in range(warmup_m5 - 1, len(m5) - 1):
        if index < next_available_index:
            continue
        decision_time = _stamp(m5[index].time) + timedelta(minutes=5)
        history = {"M5": m5[max(0, index - warmup_m5 + 1):index + 1]}
        for tf, minutes in (("M15", 15), ("H1", 60)):
            history[tf] = [
                candle for candle in higher[tf]
                if _stamp(candle.time) + timedelta(minutes=minutes) <= decision_time
            ][-warmup_m5:]
        if any(len(history[tf]) < 21 for tf in INTERVALS):
            continue
        decision = analyze_xauusd_setup(
            history, decision_time, max_stop_points=max_stop_points
        )
        if decision.get("status") != "CANDIDATE":
            continue
        candidates += 1
        signal = decision["signal"]
        future = m5[index + 1:index + 1 + lookahead_m5]
        outcome = evaluate_trade_path(
            signal["direction"], signal["entry"], signal["stop"],
            signal["target1"], signal["target2"], future,
        )
        outcome.update({
            "signal_time": m5[index].time,
            "direction": signal["direction"],
            "entry": signal["entry"],
            "stop": signal["stop"],
            "target1": signal["target1"],
            "target2": signal["target2"],
        })
        results.append(outcome)
        # Avoid overlapping trades; OPEN trades consume their full test window.
        next_available_index = index + 1 + lookahead_m5
    summary = summarize_backtest_results(results)
    summary.update({
        "candidate_count": candidates,
        "tested_trades": len(results),
        "open_or_unresolved": sum(1 for item in results if item["status"] == "OPEN"),
        "lookahead_m5": lookahead_m5,
        "warmup_m5": warmup_m5,
        "method": "walk-forward; closed candles only; stop-first same-candle assumption",
        "results": results,
    })
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", help="JSON file with M5, M15 and H1 raw candle arrays")
    parser.add_argument("--lookahead-m5", type=int, default=48)
    parser.add_argument("--warmup-m5", type=int, default=120)
    args = parser.parse_args()
    try:
        raw = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
        candles = _parse_dataset(raw)
        report = walk_forward_backtest(
            candles, lookahead_m5=args.lookahead_m5, warmup_m5=args.warmup_m5
        )
        print(json.dumps(report, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
