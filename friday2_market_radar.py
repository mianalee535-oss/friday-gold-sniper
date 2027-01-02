"""Independent F.R.I.D.A.Y. MARKET RADAR event-observation engine.

This first research slice observes completed candles around explicitly supplied,
provenance-labelled levels. It does not infer hidden orders, forecast certainty,
create executable entries, or connect to a broker. Levels must be supplied by
an independently reviewed mapper; missing provenance fails closed. The
module also maps confirmed OHLC swing levels with right-bar confirmation.
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import median
import hashlib
import math


def _stamp(value):
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware timestamps required")
    try:
        stamp.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("timestamp cannot be normalized to UTC") from exc
    return stamp


def _finite_positive_number(value):
    try:
        return (not isinstance(value, bool)
                and isinstance(value, (int, float))
                and math.isfinite(value) and value > 0)
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_candle(c):
    try:
        values = (c.open, c.high, c.low, c.close)
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not math.isfinite(v) or v <= 0 for v in values):
            return False
        return c.low <= min(c.open, c.close) <= max(c.open, c.close) <= c.high
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False


def map_confirmed_swing_levels(candles, left_bars=2, right_bars=2, max_levels=200):
    """Map confirmed OHLC swing levels without using future information.

    A pivot at index i is emitted only after right_bars later candles exist.
    formed_at is the confirmation candle time (not the earlier pivot time),
    so downstream consumers cannot treat the level as known prematurely.
    """
    unavailable = {"status": "UNAVAILABLE", "levels": [],
                   "research_only": True, "actionable": False}
    if not isinstance(candles, list):
        return {**unavailable, "reason": "Candles must be a list"}
    for name, value in (("left_bars", left_bars), ("right_bars", right_bars),
                        ("max_levels", max_levels)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            return {**unavailable, "reason": name + " must be a positive integer"}
    if len(candles) < left_bars + right_bars + 1:
        return {**unavailable, "reason": "Insufficient candles to confirm swing levels"}

    stamps = []
    previous = None
    for index, candle in enumerate(candles):
        if not _valid_candle(candle):
            return {**unavailable, "reason": "Invalid OHLC at index " + str(index)}
        try:
            stamp = _stamp(candle.time)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Invalid timestamp at index " + str(index)}
        if previous is not None and stamp <= previous:
            return {**unavailable, "reason": "Candles not strictly chronological"}
        stamps.append(stamp)
        previous = stamp

    levels = []
    stop = len(candles) - right_bars
    for index in range(left_bars, stop):
        pivot = candles[index]
        neighbours = candles[index-left_bars:index] + candles[index+1:index+right_bars+1]
        confirmed_at = candles[index + right_bars].time
        provenance = ("OHLC_SWING_V1:left=" + str(left_bars)
                      + ",right=" + str(right_bars)
                      + ",confirmed_at=" + str(confirmed_at))
        if all(pivot.high > item.high for item in neighbours):
            levels.append({
                "price": float(pivot.high), "kind": "BUY_SIDE",
                "source": "OHLC_CONFIRMED_SWING_HIGH",
                "formed_at": confirmed_at, "pivot_time": pivot.time,
                "provenance": provenance, "active": True,
            })
        if all(pivot.low < item.low for item in neighbours):
            levels.append({
                "price": float(pivot.low), "kind": "SELL_SIDE",
                "source": "OHLC_CONFIRMED_SWING_LOW",
                "formed_at": confirmed_at, "pivot_time": pivot.time,
                "provenance": provenance, "active": True,
            })

    levels.sort(key=lambda item: (_stamp(item["formed_at"]), item["kind"], item["price"]))
    if len(levels) > max_levels:
        levels = levels[-max_levels:]
    return {"status": "MAPPED", "as_of": candles[-1].time,
            "levels": levels, "level_count": len(levels),
            "method": {"left_bars": left_bars, "right_bars": right_bars,
                       "max_levels": max_levels},
            "limitations": ["OHLC swing levels are structural price references, not proof of resting liquidity",
                            "confirmation requires right_bars later candles",
                            "caller must attest candle closure and interval"],
            "research_only": True, "actionable": False}



def apply_swing_level_lifecycle(candles, levels, confirmation_closes=1):
    """Retire swing levels only after later closed candles accept beyond them.

    BUY_SIDE levels retire on a close above; SELL_SIDE levels retire on a
    close below. The formation/confirmation candle itself cannot invalidate
    its newly created level. Wick-only excursions do not retire levels.
    """
    unavailable = {"status": "UNAVAILABLE", "levels": [],
                   "research_only": True, "actionable": False}
    if not isinstance(candles, list) or not isinstance(levels, list):
        return {**unavailable, "reason": "Candles and levels must be lists"}
    if not candles:
        return {**unavailable, "reason": "At least one candle is required"}
    if (isinstance(confirmation_closes, bool)
            or not isinstance(confirmation_closes, int)
            or confirmation_closes < 1):
        return {**unavailable, "reason": "confirmation_closes must be a positive integer"}
    previous = None
    stamps = []
    for index, candle in enumerate(candles):
        if not _valid_candle(candle):
            return {**unavailable, "reason": "Invalid OHLC at index " + str(index)}
        try:
            stamp = _stamp(candle.time)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Invalid timestamp at index " + str(index)}
        if previous is not None and stamp <= previous:
            return {**unavailable, "reason": "Candles not strictly chronological"}
        stamps.append(stamp)
        previous = stamp

    output = []
    invalidated_this_scan = 0
    for raw in levels:
        if not isinstance(raw, dict):
            return {**unavailable, "reason": "Invalid level record"}
        price, kind, formed_at = raw.get("price"), raw.get("kind"), raw.get("formed_at")
        if kind not in ("BUY_SIDE", "SELL_SIDE") or not _finite_positive_number(price):
            return {**unavailable, "reason": "Invalid level kind or price"}
        source, provenance = raw.get("source"), raw.get("provenance")
        if (not isinstance(source, str) or not source.strip()
                or not isinstance(provenance, str) or not provenance.strip()
                or not formed_at):
            return {**unavailable, "reason": "Level provenance is incomplete or invalid"}
        if "active" in raw and not isinstance(raw["active"], bool):
            return {**unavailable, "reason": "Level active flag must be boolean"}
        try:
            formed_stamp = _stamp(formed_at)
        except (TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Invalid level formation timestamp"}
        if formed_stamp > stamps[-1]:
            return {**unavailable, "reason": "Level formed after candle snapshot"}
        item = dict(raw)
        if item.get("active", True) is not True:
            output.append(item)
            continue
        consecutive = 0
        invalidated_at = None
        for candle, stamp in zip(candles, stamps):
            if stamp <= formed_stamp:
                continue
            beyond = (candle.close > price if kind == "BUY_SIDE"
                      else candle.close < price)
            consecutive = consecutive + 1 if beyond else 0
            if consecutive >= confirmation_closes:
                invalidated_at = candle.time
                break
        if invalidated_at is not None:
            item["active"] = False
            item["invalidated_at"] = invalidated_at
            item["invalidation_reason"] = (
                "Consecutive closed candles accepted above BUY_SIDE level"
                if kind == "BUY_SIDE" else
                "Consecutive closed candles accepted below SELL_SIDE level")
            invalidated_this_scan += 1
        else:
            item["active"] = True
        output.append(item)
    return {"status": "EVALUATED", "levels": output,
            "active_count": sum(1 for item in output if item.get("active") is True),
            "invalidated_count": invalidated_this_scan,
            "confirmation_closes": confirmation_closes,
            "research_only": True, "actionable": False}



def scan_market_events(candles, levels, proximity_range_fraction=0.50,
                       compression_ratio=0.70, displacement_ratio=1.50):
    """Return causal event observations at the latest closed-candle timestamp.

    A level record requires: price, kind (BUY_SIDE/SELL_SIDE), source,
    formed_at, and provenance. The level must exist by the decision time.
    Candle interval/finality is the caller's responsibility and must be
    independently attested before any live integration.
    """
    if not isinstance(candles, list) or len(candles) < 5:
        return {"status": "UNAVAILABLE", "reason": "At least five closed candles required",
                "events": [], "research_only": True, "actionable": False}
    if not isinstance(levels, list):
        return {"status": "UNAVAILABLE", "reason": "Levels must be a list",
                "events": [], "research_only": True, "actionable": False}
    for name, value in (("proximity_range_fraction", proximity_range_fraction),
                        ("compression_ratio", compression_ratio),
                        ("displacement_ratio", displacement_ratio)):
        if not _finite_positive_number(value):
            raise ValueError(name + " must be a finite positive number")

    previous = None
    stamps = []
    for index, candle in enumerate(candles):
        if not _valid_candle(candle):
            return {"status": "UNAVAILABLE", "reason": "Invalid OHLC at index " + str(index),
                    "events": [], "research_only": True, "actionable": False}
        try:
            stamp = _stamp(candle.time)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return {"status": "UNAVAILABLE", "reason": "Invalid timestamp at index " + str(index),
                    "events": [], "research_only": True, "actionable": False}
        if previous is not None and stamp <= previous:
            return {"status": "UNAVAILABLE", "reason": "Candles not strictly chronological",
                    "events": [], "research_only": True, "actionable": False}
        previous = stamp
        stamps.append(stamp)

    current, prior = candles[-1], candles[-2]
    ranges = [c.high - c.low for c in candles[-5:-1]]
    baseline = median(ranges)
    if baseline <= 0:
        return {"status": "UNAVAILABLE", "reason": "Zero baseline range",
                "events": [], "research_only": True, "actionable": False}
    current_range = current.high - current.low
    body_ratio = abs(current.close - current.open) / baseline
    recent_ratio = current_range / baseline
    events = []

    def emit(kind, level, evidence, interpretation):
        event_id = hashlib.sha256(
            (str(current.time) + "|" + str(level["source"]) + "|" + kind
             + "|" + str(level["price"]) + "|" + str(level["provenance"])
             + "|" + _stamp(level["formed_at"]).astimezone(timezone.utc).isoformat()
             ).encode()).hexdigest()[:20]
        events.append({
            "event_id": event_id, "event_type": kind, "time": current.time,
            "level_price": float(level["price"]), "level_kind": level["kind"],
            "level_source": level["source"], "level_provenance": level["provenance"],
            "evidence": evidence, "interpretation": interpretation,
            "bullish_hypothesis": "Possible upward response; require subsequent evidence.",
            "bearish_hypothesis": "Possible downward response; require subsequent evidence.",
            "invalidation": "A later closed candle accepting price beyond the observed level may invalidate a rejection hypothesis.",
            "confidence": None, "probability": None,
            "research_only": True, "actionable": False,
        })

    def unavailable_level(reason):
        return {"status": "UNAVAILABLE", "reason": reason,
                "as_of": current.time, "valid_level_count": 0,
                "event_count": 0, "events": [],
                "research_only": True, "actionable": False}

    valid_levels = 0
    seen_levels = set()
    for level_index, level in enumerate(levels):
        if not isinstance(level, dict):
            return unavailable_level("Invalid level record at index " + str(level_index))
        price, kind = level.get("price"), level.get("kind")
        source, provenance, formed_at = (level.get("source"),
                                         level.get("provenance"),
                                         level.get("formed_at"))
        # A numerically invalid price is an unusable observation, not a schema
        # ambiguity; exclude it while preserving the scan's other valid levels.
        if not _finite_positive_number(price):
            continue
        if (kind not in ("BUY_SIDE", "SELL_SIDE")
                or not isinstance(source, str) or not source.strip()
                or not isinstance(provenance, str) or not provenance.strip()):
            return unavailable_level("Invalid level schema or provenance at index " + str(level_index))
        if "active" in level and not isinstance(level["active"], bool):
            return unavailable_level("Invalid level active flag at index " + str(level_index))
        if not isinstance(formed_at, str) or not formed_at.strip():
            return unavailable_level("Invalid level formation timestamp at index " + str(level_index))
        try:
            formed_stamp = _stamp(formed_at)
            # A level confirmed at the current candle's close was not
            # knowable during that candle's earlier high/low excursion.
            # First permit it on a strictly later decision candle.
            if formed_stamp >= stamps[-1]:
                continue
        except (TypeError, ValueError, OverflowError):
            return unavailable_level("Invalid level formation timestamp at index " + str(level_index))
        if level.get("active", True) is not True:
            continue
        try:
            formed_at_utc = formed_stamp.astimezone(timezone.utc).isoformat()
        except (ValueError, OverflowError):
            return unavailable_level("Level formation timestamp cannot be normalized to UTC at index "
                                     + str(level_index))
        # Numeric representations such as 100 and 100.0 identify the same level.
        identity = (float(price), kind, str(source), str(provenance), formed_at_utc)
        if identity in seen_levels:
            continue
        seen_levels.add(identity)
        valid_levels += 1
        distance = abs(current.close - price)
        near = distance <= baseline * proximity_range_fraction
        if near:
            emit("LEVEL_PROXIMITY", level,
                 {"distance_points": round(distance, 5),
                  "distance_in_baseline_ranges": round(distance / baseline, 5),
                  "baseline_range_points": round(baseline, 5)},
                 "Price is near a provenance-labelled mapped level; direction is unresolved.")
        if kind == "BUY_SIDE":
            if current.high > price and current.close < price:
                emit("BUY_SIDE_SWEEP_REJECTION", level,
                     {"wick_beyond_level": round(current.high - price, 5),
                      "close_back_below": round(price - current.close, 5)},
                     "Observable buy-side excursion and close back below; not proof of stop orders.")
            if prior.close <= price and current.close > price and current.close > current.open:
                emit("BUY_SIDE_BREAK_ACCEPTANCE_CANDIDATE", level,
                     {"prior_close": prior.close, "current_close": current.close},
                     "Close crossed above the mapped level; acceptance needs later-bar validation.")
        else:
            if current.low < price and current.close > price:
                emit("SELL_SIDE_SWEEP_REJECTION", level,
                     {"wick_beyond_level": round(price - current.low, 5),
                      "close_back_above": round(current.close - price, 5)},
                     "Observable sell-side excursion and close back above; not proof of stop orders.")
            if prior.close >= price and current.close < price and current.close < current.open:
                emit("SELL_SIDE_BREAK_ACCEPTANCE_CANDIDATE", level,
                     {"prior_close": prior.close, "current_close": current.close},
                     "Close crossed below the mapped level; acceptance needs later-bar validation.")

    if recent_ratio <= compression_ratio:
        events.append({"event_id": hashlib.sha256(
            (str(current.time) + "|COMPRESSION").encode()).hexdigest()[:20],
            "event_type": "RANGE_COMPRESSION", "time": current.time,
            "evidence": {"recent_to_baseline_range_ratio": round(recent_ratio, 5)},
            "interpretation": "Recent ranges are compressed relative to the local baseline; breakout direction unknown.",
            "bullish_hypothesis": "Expansion may resolve upward after confirmation.",
            "bearish_hypothesis": "Expansion may resolve downward after confirmation.",
            "confidence": None, "probability": None,
            "research_only": True, "actionable": False})
    if body_ratio >= displacement_ratio:
        events.append({"event_id": hashlib.sha256(
            (str(current.time) + "|DISPLACEMENT").encode()).hexdigest()[:20],
            "event_type": "RANGE_EXPANSION_DISPLACEMENT", "time": current.time,
            "evidence": {"body_to_baseline_range_ratio": round(body_ratio, 5),
                         "direction": "UP" if current.close > current.open else
                                      "DOWN" if current.close < current.open else "FLAT"},
            "interpretation": "Large candle body relative to local range; not order-flow evidence.",
            "bullish_hypothesis": "Upward displacement may continue if accepted.",
            "bearish_hypothesis": "Downward displacement may continue if accepted.",
            "confidence": None, "probability": None,
            "research_only": True, "actionable": False})

    return {"status": "SCANNED" if valid_levels else "SCANNED_LEVELS_UNAVAILABLE",
            "as_of": current.time, "valid_level_count": valid_levels,
            "event_count": len(events), "events": events,
            "diagnostics": {"baseline_range_points": round(baseline, 5),
                            "current_range_points": round(current_range, 5),
                            "body_to_baseline_range_ratio": round(body_ratio, 5),
                            "recent_to_baseline_range_ratio": round(recent_ratio, 5)},
            "limitations": ["OHLC-only; no tick/bid-ask/order-book evidence",
                            "level quality depends on upstream provenance",
                            "caller must attest candle closure and interval",
                            "no calibrated probabilities or execution model"],
            "research_only": True, "actionable": False}

def scan_market_events_with_mapped_levels(candles, left_bars=2, right_bars=2,
                                          max_levels=200,
                                          proximity_range_fraction=0.50,
                                          compression_ratio=0.70,
                                          displacement_ratio=1.50):
    """Map causal swing levels, then scan the same closed-candle snapshot."""
    mapping = map_confirmed_swing_levels(
        candles, left_bars=left_bars, right_bars=right_bars,
        max_levels=max_levels)
    if mapping["status"] != "MAPPED":
        return {"status": "UNAVAILABLE", "reason": mapping.get("reason", "Level mapping unavailable"),
                "events": [], "level_mapping": mapping,
                "research_only": True, "actionable": False}
    lifecycle = apply_swing_level_lifecycle(candles, mapping["levels"])
    if lifecycle["status"] != "EVALUATED":
        return {"status": "UNAVAILABLE", "reason": lifecycle.get("reason", "Level lifecycle unavailable"),
                "events": [], "level_mapping": mapping,
                "level_lifecycle": lifecycle,
                "research_only": True, "actionable": False}
    result = scan_market_events(
        candles, lifecycle["levels"],
        proximity_range_fraction=proximity_range_fraction,
        compression_ratio=compression_ratio,
        displacement_ratio=displacement_ratio)
    result["level_mapping"] = {
        "status": mapping["status"],
        "level_count": mapping["level_count"],
        "method": mapping["method"],
        "as_of": mapping["as_of"],
    }
    result["level_lifecycle"] = {
        "status": lifecycle["status"],
        "active_count": lifecycle["active_count"],
        "invalidated_count": lifecycle["invalidated_count"],
    }
    return result
