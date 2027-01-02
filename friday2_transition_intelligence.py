"""Causal liquidity-to-structure transition research engine."""
from datetime import datetime, timezone
from statistics import median
import math


def _stamp(value):
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    return stamp.astimezone(timezone.utc)


def _valid(candles):
    if not isinstance(candles, list) or len(candles) < 8:
        return False
    previous = None
    for c in candles:
        try:
            values = (c.open, c.high, c.low, c.close)
            if any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) or v <= 0 for v in values):
                return False
            if c.low > min(c.open, c.close) or c.high < max(c.open, c.close):
                return False
            stamp = _stamp(c.time)
            if previous is not None and stamp <= previous:
                return False
            previous = stamp
        except (AttributeError, TypeError, ValueError, OverflowError):
            return False
    return True


def analyze_transition_sequences(candles, levels, displacement_ratio=1.5,
                                 retest_tolerance_fraction=0.25, max_stage_bars=8):
    """Observe sweep -> displacement -> structure shift -> retest -> outcome.

    BUY_SIDE sweep creates a bearish hypothesis; SELL_SIDE sweep a bullish one.
    The structure reference is a 2-left/2-right pivot confirmed before sweep.
    This is OHLC research evidence only, never an entry or execution signal.
    """
    unavailable = {"status": "UNAVAILABLE", "sequences": [],
                   "research_only": True, "actionable": False}
    if not _valid(candles):
        return {**unavailable, "reason": "At least eight valid chronological closed candles required."}
    if not isinstance(levels, list):
        return {**unavailable, "reason": "Levels must be a list."}
    for name, value in (("displacement_ratio", displacement_ratio),
                        ("retest_tolerance_fraction", retest_tolerance_fraction)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            return {**unavailable, "reason": name + " must be finite and positive."}
    if isinstance(max_stage_bars, bool) or not isinstance(max_stage_bars, int) or max_stage_bars < 1:
        return {**unavailable, "reason": "max_stage_bars must be a positive integer."}

    stamps = [_stamp(c.time) for c in candles]
    results = []
    for li, level in enumerate(levels):
        if not isinstance(level, dict):
            return {**unavailable, "reason": "Invalid level record."}
        price, kind = level.get("price"), level.get("kind")
        if (isinstance(price, bool) or not isinstance(price, (int, float))
                or not math.isfinite(price) or price <= 0
                or kind not in ("BUY_SIDE", "SELL_SIDE")
                or not isinstance(level.get("source"), str) or not level["source"].strip()
                or not isinstance(level.get("provenance"), str) or not level["provenance"].strip()):
            return {**unavailable, "reason": "Level schema or provenance invalid."}
        try:
            known = _stamp(level.get("formed_at"))
        except (TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Level formed_at must be timezone-aware."}
        if known > stamps[-1]:
            return {**unavailable, "reason": "Level is from after the candle snapshot."}
        if level.get("active", True) is not True:
            continue

        direction = "BEARISH" if kind == "BUY_SIDE" else "BULLISH"
        sweep = next((i for i, c in enumerate(candles) if stamps[i] > known and
                      ((c.high > price and c.close < price) if kind == "BUY_SIDE"
                       else (c.low < price and c.close > price))), None)
        if sweep is None:
            continue

        pivots = []
        for i in range(2, sweep - 1):
            p = candles[i]
            neighbours = candles[i-2:i] + candles[i+1:i+3]
            confirmed = i + 2
            if confirmed >= sweep:
                continue
            if direction == "BEARISH" and all(p.low < x.low for x in neighbours):
                pivots.append((i, p.low, confirmed))
            elif direction == "BULLISH" and all(p.high > x.high for x in neighbours):
                pivots.append((i, p.high, confirmed))
        base = {"level_index": li, "level_price": float(price), "direction": direction,
                "sweep_at": candles[sweep].time}
        if not pivots:
            results.append({**base, "status": "SWEEP_ONLY",
                            "missing_stage": "PRE_SWEEP_CONFIRMED_STRUCTURE_REFERENCE"})
            continue
        pi, structure_price, pc = pivots[-1]
        base["structure_reference"] = {"price": float(structure_price),
                                       "pivot_time": candles[pi].time,
                                       "confirmed_at": candles[pc].time}

        displacement = None
        for i in range(sweep + 1, min(len(candles), sweep + max_stage_bars + 1)):
            prior_ranges = [x.high-x.low for x in candles[max(0, i-4):i]]
            if len(prior_ranges) < 3 or median(prior_ranges) <= 0:
                continue
            c = candles[i]
            directional = c.close < c.open if direction == "BEARISH" else c.close > c.open
            if directional and abs(c.close-c.open) >= median(prior_ranges)*displacement_ratio:
                displacement = i
                break
        if displacement is None:
            results.append({**base, "status": "SWEEP_ONLY", "missing_stage": "DIRECTIONAL_DISPLACEMENT"})
            continue
        base["displacement_at"] = candles[displacement].time
        ranges = [x.high-x.low for x in candles[max(0, displacement-4):displacement]]
        base["displacement_body_ratio"] = round(
            abs(candles[displacement].close-candles[displacement].open)/median(ranges), 5)

        shift = next((i for i in range(displacement, min(len(candles), displacement+max_stage_bars+1))
                      if (candles[i].close < structure_price if direction == "BEARISH"
                          else candles[i].close > structure_price)), None)
        if shift is None:
            results.append({**base, "status": "DISPLACEMENT_ONLY",
                            "missing_stage": "CLOSE_CONFIRMED_STRUCTURE_SHIFT"})
            continue
        base["structure_shift"] = {"kind": "BEARISH_STRUCTURE_SHIFT" if direction == "BEARISH"
                                   else "BULLISH_STRUCTURE_SHIFT",
                                   "level": float(structure_price),
                                   "time": candles[shift].time, "close_confirmed": True}
        local = median([x.high-x.low for x in candles[max(0, shift-4):shift+1]])
        tolerance = max(local*retest_tolerance_fraction, 1e-9)
        retest = rejection = failure = None
        for i in range(shift+1, min(len(candles), shift+max_stage_bars+1)):
            c = candles[i]
            touched = c.low <= structure_price+tolerance and c.high >= structure_price-tolerance
            if retest is None and touched:
                retest = i
            # A touch candle only establishes the retest. Require a later
            # closed candle to confirm rejection or failure as a distinct stage.
            if retest is not None and i > retest:
                rejected = c.close < structure_price-tolerance if direction == "BEARISH" else c.close > structure_price+tolerance
                failed = c.close > structure_price+tolerance if direction == "BEARISH" else c.close < structure_price-tolerance
                if rejected:
                    rejection = i
                    break
                if failed:
                    failure = i
                    break
        if retest is None:
            results.append({**base, "status": "STRUCTURE_SHIFT_CONFIRMED", "missing_stage": "RETEST"})
        elif rejection is not None:
            results.append({**base, "status": "RETEST_REJECTION_CONFIRMED",
                            "retest_at": candles[retest].time, "rejection_at": candles[rejection].time})
        elif failure is not None:
            results.append({**base, "status": "RETEST_FAILED",
                            "retest_at": candles[retest].time, "failure_at": candles[failure].time})
        else:
            results.append({**base, "status": "RETEST_PENDING",
                            "retest_at": candles[retest].time,
                            "missing_stage": "CLOSE_CONFIRMED_REJECTION_OR_FAILURE"})
    return {"status": "READY", "as_of": candles[-1].time,
            "sequence_count": len(results), "sequences": results,
            "parameters": {"displacement_ratio": displacement_ratio,
                           "retest_tolerance_fraction": retest_tolerance_fraction,
                           "max_stage_bars": max_stage_bars},
            "limitations": ["OHLC-only hypotheses; no hidden liquidity/order-flow inference.",
                            "Structure pivot must be confirmed before the sweep.",
                            "Stages are sequential; no future candle is used to confirm an earlier stage.",
                            "Research-only; no probability, entry, or execution authorization."],
            "research_only": True, "actionable": False}
