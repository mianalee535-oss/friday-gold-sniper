"""Small, causal, two-sided Jaal Control research engine.

Builds a pre-mapped level set from closed candles and evaluates both sweep-
reversal and break-flip scenarios with aggressive and confirmed entry models.
It emits research candidates only; it never places orders or authorizes trades.
All thresholds are provisional research parameters, not attested strategy rules.
"""
from __future__ import annotations

import hashlib
from math import isfinite
from datetime import datetime, timezone

from friday2_core import (Candle, atr, equal_levels, swing_points,
                          detect_supply_demand_zones)


BODY_ATR_MULTIPLIER = 0.35
LEVEL_TOLERANCE_ATR_MULTIPLIER = 0.15
STOP_BUFFER = 0.01


def _stamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("Jaal candles require timezone-aware timestamps")
    return stamp.astimezone(timezone.utc)


def _valid(rows: list[Candle]) -> bool:
    if not isinstance(rows, list) or len(rows) < 3:
        return False
    previous = None
    for candle in rows:
        if not isinstance(candle, Candle):
            return False
        values = (candle.open, candle.high, candle.low, candle.close)
        if any(not isinstance(v, (int, float)) or isinstance(v, bool)
               or v != v or abs(v) == float("inf") or v <= 0 for v in values):
            return False
        if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close):
            return False
        if candle.low > candle.high:
            return False
        try:
            stamp = _stamp(candle.time)
        except (TypeError, ValueError):
            return False
        if previous is not None and stamp <= previous:
            return False
        previous = stamp
    return True


def _level_id(kind: str, price: float, source: str, formed_at: str) -> str:
    raw = f"{kind}|{price:.2f}|{source}|{formed_at}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_jaal_map(candles_by_timeframe: dict) -> dict:
    """Map prior-day and confirmed M15 liquidity levels using closed candles only."""
    if not isinstance(candles_by_timeframe, dict):
        return {"status": "UNAVAILABLE", "reason": "Timeframe candle map missing", "levels": []}
    m5 = candles_by_timeframe.get("M5", [])
    m15 = candles_by_timeframe.get("M15", [])
    if not _valid(m5) or not _valid(m15):
        return {"status": "UNAVAILABLE", "reason": "Insufficient or invalid closed M5/M15 candles", "levels": []}

    levels = []
    latest_day = _stamp(m5[-1].time).date()
    prior_day = None
    prior_rows = []
    for candle in m5:
        day = _stamp(candle.time).date()
        if day < latest_day and (prior_day is None or day > prior_day):
            prior_day = day
            prior_rows = [candle]
        elif day == prior_day:
            prior_rows.append(candle)
    if prior_rows:
        levels.extend([
            {"kind": "BUY_SIDE", "price": round(max(c.high for c in prior_rows), 2),
             "source": "PDH", "timeframe": "M5", "formed_at": prior_rows[-1].time},
            {"kind": "SELL_SIDE", "price": round(min(c.low for c in prior_rows), 2),
             "source": "PDL", "timeframe": "M5", "formed_at": prior_rows[-1].time},
        ])

    m15_atr = atr(m15)
    tolerance = max((m15_atr or 0.0) * LEVEL_TOLERANCE_ATR_MULTIPLIER, 0.01)
    highs, lows = swing_points(m15, left=2, right=2)
    for index, price in highs[-12:]:
        levels.append({"kind": "BUY_SIDE", "price": round(price, 2),
                       "source": "CONFIRMED_SWING_HIGH", "timeframe": "M15",
                       "formed_at": m15[index].time})
    for index, price in lows[-12:]:
        levels.append({"kind": "SELL_SIDE", "price": round(price, 2),
                       "source": "CONFIRMED_SWING_LOW", "timeframe": "M15",
                       "formed_at": m15[index].time})
    for price in equal_levels(highs[-12:], tolerance)[-6:]:
        levels.append({"kind": "BUY_SIDE", "price": round(price, 2),
                       "source": "EQH", "timeframe": "M15", "formed_at": m15[-1].time})
    for price in equal_levels(lows[-12:], tolerance)[-6:]:
        levels.append({"kind": "SELL_SIDE", "price": round(price, 2),
                       "source": "EQL", "timeframe": "M15", "formed_at": m15[-1].time})

    # Add active M15 supply/demand zone edges. The two edges are separately
    # mapped so rejection and accepted-break/flip scenarios can be evaluated.
    if m15_atr is not None:
        for zone in detect_supply_demand_zones(m15, "M15", m15_atr):
            if zone.invalidated:
                continue
            if zone.kind == "SUPPLY":
                levels.extend([
                    {"kind": "BUY_SIDE", "price": round(zone.low, 2),
                     "source": "SUPPLY_ZONE_LOWER", "timeframe": "M15",
                     "formed_at": zone.formed_at, "zone_low": round(zone.low, 2),
                     "zone_high": round(zone.high, 2)},
                    {"kind": "BUY_SIDE", "price": round(zone.high, 2),
                     "source": "SUPPLY_ZONE_UPPER_FLIP", "timeframe": "M15",
                     "formed_at": zone.formed_at, "zone_low": round(zone.low, 2),
                     "zone_high": round(zone.high, 2)},
                ])
            elif zone.kind == "DEMAND":
                levels.extend([
                    {"kind": "SELL_SIDE", "price": round(zone.high, 2),
                     "source": "DEMAND_ZONE_UPPER", "timeframe": "M15",
                     "formed_at": zone.formed_at, "zone_low": round(zone.low, 2),
                     "zone_high": round(zone.high, 2)},
                    {"kind": "SELL_SIDE", "price": round(zone.low, 2),
                     "source": "DEMAND_ZONE_LOWER_FLIP", "timeframe": "M15",
                     "formed_at": zone.formed_at, "zone_low": round(zone.low, 2),
                     "zone_high": round(zone.high, 2)},
                ])

    unique = {}
    for item in levels:
        key = (item["kind"], item["price"], item["source"])
        unique.setdefault(key, item)
    latest_price = m5[-1].close
    # Keep the map operationally compact: nearest eight levels on each side,
    # while reserving room for PDH/PDL whenever they are actually available.
    ordered = []
    for kind in ("BUY_SIDE", "SELL_SIDE"):
        side = [item for item in unique.values() if item["kind"] == kind]
        side.sort(key=lambda item: (
            0 if item["source"] in ("PDH", "PDL") else 1,
            abs(item["price"] - latest_price),
            item["source"],
        ))
        ordered.extend(side[:8])
    ordered.sort(key=lambda item: (item["kind"], item["price"], item["source"]))
    for item in ordered:
        item["level_id"] = _level_id(item["kind"], item["price"], item["source"], item["formed_at"])
        item["state"] = "MAPPED"
        item["scenarios"] = ["SWEEP_REVERSAL", "BREAK_FLIP"]
        if item["kind"] == "BUY_SIDE":
            sweep_direction, flip_direction = "SELL", "BUY"
        else:
            sweep_direction, flip_direction = "BUY", "SELL"
        item["scenario_templates"] = {
            "SWEEP_REVERSAL": {
                "direction": sweep_direction,
                "aggressive_entry": "DISPLACEMENT_BODY_MIDPOINT_LIMIT",
                "confirmed_entry": "RETEST_REJECTION",
                "stop_anchor": "TRIGGER_CANDLE_WICK",
                "target_rule": "NEAREST_MAPPED_OPPOSING_MAGNETS",
            },
            "BREAK_FLIP": {
                "direction": flip_direction,
                "aggressive_entry": "DISPLACEMENT_BODY_MIDPOINT_LIMIT",
                "confirmed_entry": "RETEST_REJECTION",
                "stop_anchor": "TRIGGER_CANDLE_WICK",
                "target_rule": "NEAREST_MAPPED_OPPOSING_MAGNETS",
            },
        }
    return {
        "status": "MAPPED" if ordered else "NO_LEVELS",
        "as_of": m5[-1].time,
        "level_count": len(ordered),
        "missing_sources": [] if prior_rows else ["PDH", "PDL"],
        "coverage_note": None if prior_rows else "Prior UTC day is outside supplied M5 history; PDH/PDL not fabricated",
        "last_closed_m5": {
            "time": m5[-1].time, "open": m5[-1].open, "high": m5[-1].high,
            "low": m5[-1].low, "close": m5[-1].close,
        },
        "recent_m5_window": [
            {"time": row.time, "high": row.high, "low": row.low, "close": row.close}
            for row in m5[-4:]
        ],
        "levels": ordered,
        "parameters": {
            "swing_left_right": 2,
            "equal_level_tolerance_atr": LEVEL_TOLERANCE_ATR_MULTIPLIER,
            "status": "PROVISIONAL_NOT_STRATEGY_ATTESTED",
        },
    }


def _make_candidate(level: dict, direction: str, model: str, setup: str,
                    entry: float, stop: float, candle_time: str,
                    levels: list[dict]) -> dict:
    risk = abs(entry - stop)
    ahead = sorted(
        (x["price"] for x in levels
         if (x["price"] > entry if direction == "BUY" else x["price"] < entry)),
        reverse=(direction == "SELL"),
    )
    target1 = (ahead[0] - STOP_BUFFER if direction == "BUY" else ahead[0] + STOP_BUFFER) if ahead else None
    target2 = (ahead[1] - STOP_BUFFER if direction == "BUY" else ahead[1] + STOP_BUFFER) if len(ahead) > 1 else None
    return {
        "candidate_id": hashlib.sha256(
            f'{level["level_id"]}|{setup}|{model}|{candle_time}'.encode("utf-8")
        ).hexdigest()[:20],
        "level_id": level["level_id"],
        "level_source": level["source"],
        "setup": setup,
        "entry_model": model,
        "direction": direction,
        "entry": round(entry, 2),
        "stop": round(stop, 2),
        "stop_distance_points": round(risk, 2),
        "target1": round(target1, 2) if target1 is not None else None,
        "target2": round(target2, 2) if target2 is not None else None,
        "candle_time": candle_time,
        "status": "RESEARCH_CANDIDATE" if target1 is not None and risk > 0 else "INCOMPLETE_LEVEL_PLAN",
        "research_classification": "RESEARCH_ONLY",
        "actionable": False,
    }


def evaluate_jaal_entries(candles_by_timeframe: dict, jaal_map: dict) -> dict:
    """Evaluate two-sided sweep/flip scenarios and both entry models causally."""
    m5 = candles_by_timeframe.get("M5", []) if isinstance(candles_by_timeframe, dict) else []
    if not _valid(m5) or not isinstance(jaal_map, dict):
        return {"status": "WAIT", "candidates": [], "reason": "Valid mapped levels and closed M5 candles required"}
    levels = jaal_map.get("levels")
    if not isinstance(levels, list) or not levels:
        return {"status": "WAIT", "candidates": [], "reason": "Valid mapped levels and closed M5 candles required"}
    for level in levels:
        if (not isinstance(level, dict)
                or level.get("kind") not in {"BUY_SIDE", "SELL_SIDE"}
                or not isinstance(level.get("level_id"), str) or not level["level_id"].strip()
                or not isinstance(level.get("source"), str) or not level["source"].strip()
                or isinstance(level.get("price"), bool)
                or not isinstance(level.get("price"), (int, float))
                or not isfinite(level["price"]) or level["price"] <= 0):
            return {"status": "WAIT", "candidates": [],
                    "reason": "Mapped liquidity levels failed schema/price validation"}
    if len(m5) < 16:
        return {"status": "WAIT", "candidates": [], "reason": "At least 16 closed M5 candles required"}
    previous, current = m5[-2], m5[-1]
    volatility = atr(m5)
    if volatility is None or volatility <= 0:
        return {"status": "WAIT", "candidates": [], "reason": "M5 volatility calculation unavailable"}
    body = abs(current.close - current.open)
    displacement = body >= volatility * BODY_ATR_MULTIPLIER
    bullish = current.close > current.open
    bearish = current.close < current.open
    tolerance = max(volatility * LEVEL_TOLERANCE_ATR_MULTIPLIER, 0.01)
    candidates = []

    for level in levels:
        price = level["price"]
        if level["kind"] == "BUY_SIDE":
            # Buy-side sweep: rejection below liquidity -> SELL reversal.
            if displacement and bearish and current.high > price and current.close < price:
                candidates.append(_make_candidate(level, "SELL", "AGGRESSIVE", "SWEEP_REVERSAL",
                                                  (current.open + current.close) / 2,
                                                  current.high + STOP_BUFFER, current.time, levels))
            if (bearish and previous.high > price and previous.close < price
                    and current.high <= price + tolerance and current.close < price):
                candidates.append(_make_candidate(level, "SELL", "CONFIRMED", "SWEEP_REVERSAL",
                                                  current.close, current.high + STOP_BUFFER,
                                                  current.time, jaal_map["levels"]))
            # Accepted break above buy-side liquidity -> BUY flip/continuation.
            if displacement and bullish and previous.close <= price and current.close > price:
                candidates.append(_make_candidate(level, "BUY", "AGGRESSIVE", "BREAK_FLIP",
                                                  (current.open + current.close) / 2,
                                                  current.low - STOP_BUFFER, current.time, jaal_map["levels"]))
            if (bullish and previous.close > price and current.low <= price + tolerance
                    and current.close > price):
                candidates.append(_make_candidate(level, "BUY", "CONFIRMED", "BREAK_FLIP",
                                                  current.close, current.low - STOP_BUFFER,
                                                  current.time, jaal_map["levels"]))
        elif level["kind"] == "SELL_SIDE":
            # Sell-side sweep: rejection above liquidity -> BUY reversal.
            if displacement and bullish and current.low < price and current.close > price:
                candidates.append(_make_candidate(level, "BUY", "AGGRESSIVE", "SWEEP_REVERSAL",
                                                  (current.open + current.close) / 2,
                                                  current.low - STOP_BUFFER, current.time, jaal_map["levels"]))
            if (bullish and previous.low < price and previous.close > price
                    and current.low >= price - tolerance and current.close > price):
                candidates.append(_make_candidate(level, "BUY", "CONFIRMED", "SWEEP_REVERSAL",
                                                  current.close, current.low - STOP_BUFFER,
                                                  current.time, jaal_map["levels"]))
            # Accepted break below sell-side liquidity -> SELL flip/continuation.
            if displacement and bearish and previous.close >= price and current.close < price:
                candidates.append(_make_candidate(level, "SELL", "AGGRESSIVE", "BREAK_FLIP",
                                                  (current.open + current.close) / 2,
                                                  current.high + STOP_BUFFER, current.time, jaal_map["levels"]))
            if (bearish and previous.close < price and current.high >= price - tolerance
                    and current.close < price):
                candidates.append(_make_candidate(level, "SELL", "CONFIRMED", "BREAK_FLIP",
                                                  current.close, current.high + STOP_BUFFER,
                                                  current.time, jaal_map["levels"]))

    directions = {item["direction"] for item in candidates if item["status"] == "RESEARCH_CANDIDATE"}
    conflict = len(directions) > 1
    if conflict:
        for item in candidates:
            item["status"] = "BLOCKED_AMBIGUOUS_TWO_WAY"
            item["reason"] = "Opposing Jaal scenarios triggered in the same scan"
    return {
        "status": "AMBIGUOUS" if conflict else "CANDIDATES" if candidates else "NO_CANDIDATE",
        "candidate_count": len(candidates),
        "conflict": conflict,
        "candidates": candidates,
        "parameters": {
            "displacement_body_atr": BODY_ATR_MULTIPLIER,
            "level_tolerance_atr": LEVEL_TOLERANCE_ATR_MULTIPLIER,
            "stop_buffer_points": STOP_BUFFER,
            "status": "PROVISIONAL_NOT_STRATEGY_ATTESTED",
        },
        "research_classification": "RESEARCH_ONLY",
        "actionable": False,
    }


def analyze_jaal_control(candles_by_timeframe: dict) -> dict:
    """Build the map and evaluate current two-sided research candidates."""
    jaal_map = build_jaal_map(candles_by_timeframe)
    if jaal_map.get("status") not in ("MAPPED",):
        return {"status": "WAIT", "jaal_map": jaal_map, "entry_evaluation": {
            "status": "WAIT", "candidates": [], "reason": jaal_map.get("reason", "No mapped levels")}}
    evaluation = evaluate_jaal_entries(candles_by_timeframe, jaal_map)
    return {
        "status": evaluation["status"],
        "jaal_map": jaal_map,
        "entry_evaluation": evaluation,
        "research_classification": "RESEARCH_ONLY",
        "actionable": False,
    }
