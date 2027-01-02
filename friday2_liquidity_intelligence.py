"""Integrated causal liquidity and market-structure intelligence.

Research-only: deterministic OHLC hypotheses, not institutional order-flow data,
not a trade signal, and never an execution authorization.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from math import isfinite
from typing import Any

from friday2_core import (
    Candle, Zone, atr, swing_points, equal_levels, detect_fvg,
    detect_order_blocks, detect_supply_demand_zones,
)


def _time(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timestamps must be timezone-aware")
    return stamp.astimezone(timezone.utc)


def _finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _valid_candles(candles: Any) -> bool:
    if not isinstance(candles, list) or len(candles) < 12:
        return False
    previous = None
    for candle in candles:
        if not isinstance(candle, Candle):
            return False
        values = (candle.open, candle.high, candle.low, candle.close)
        if any(not _finite_number(v) or v <= 0 for v in values):
            return False
        if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close):
            return False
        try:
            stamp = _time(candle.time)
        except (TypeError, ValueError, OverflowError):
            return False
        if previous is not None and stamp <= previous:
            return False
        previous = stamp
    return True


def _valid_timeframe_candles(candles: Any, timeframe: str) -> bool:
    minutes = {"M5": 5, "M15": 15, "H1": 60, "H4": 240}.get(timeframe)
    if minutes is None or not _valid_candles(candles):
        return False
    try:
        previous = None
        for candle in candles:
            stamp = _time(candle.time)
            if previous is not None:
                seconds = (stamp - previous).total_seconds()
                if seconds <= 0 or seconds % (minutes * 60) != 0:
                    return False
            previous = stamp
        return True
    except (TypeError, ValueError, OverflowError):
        return False


def _level(kind: str, price: float, source: str, timeframe: str,
           formed_at: str, confirmed_at: str | None = None) -> dict:
    return {"kind": kind, "price": round(float(price), 2), "source": source,
            "timeframe": timeframe, "formed_at": formed_at,
            "confirmed_at": confirmed_at or formed_at}


def _level_lifecycle(candles: list[Candle], level: dict, tolerance: float) -> dict:
    """Classify level state using candles strictly after confirmation."""
    price = level["price"]
    kind = level["kind"]
    state = "ACTIVE"
    tests = 0
    sweep = None
    break_event = None
    for candle in candles:
        if _time(candle.time) <= _time(level["confirmed_at"]):
            continue
        overlaps = candle.low <= price + tolerance and candle.high >= price - tolerance
        if overlaps:
            tests += 1
        if state == "BROKEN_ACCEPTED":
            # A later close back through the level classifies a failed break.
            # The original break timestamp is retained for an auditable chain.
            reclaimed = ((kind == "BUY_SIDE" and candle.close < price - tolerance)
                         or (kind != "BUY_SIDE" and candle.close > price + tolerance))
            if reclaimed:
                state = "BREAK_RECLAIMED"
                break_event["reclaimed_at"] = candle.time
                break_event["outcome"] = "FAILED_BREAK_RECLAIMED"
                break
            continue
        if kind == "BUY_SIDE":
            if candle.high > price + tolerance and candle.close < price:
                state, sweep = "SWEPT_RECLAIMED", {
                    "time": candle.time, "extreme": round(candle.high, 2)}
            elif candle.close > price + tolerance:
                state, break_event = "BROKEN_ACCEPTED", {
                    "time": candle.time, "outcome": "AWAITING_FOLLOW_THROUGH"}
        else:
            if candle.low < price - tolerance and candle.close > price:
                state, sweep = "SWEPT_RECLAIMED", {
                    "time": candle.time, "extreme": round(candle.low, 2)}
            elif candle.close < price - tolerance:
                state, break_event = "BROKEN_ACCEPTED", {
                    "time": candle.time, "outcome": "AWAITING_FOLLOW_THROUGH"}
        if state == "SWEPT_RECLAIMED":
            break
    return {**level, "state": state, "tests": tests,
            "sweep": sweep, "break": break_event}


def _zone_lifecycle(candles: list[Candle], zone: Zone) -> dict:
    """Replay zone interaction from its confirmation time without future leakage.

    Fill ratio is a geometric OHLC penetration estimate, not traded volume or
    an order-book measure. It records the deepest observed penetration.
    """
    known = zone.confirmed_at or zone.formed_at
    bullish = zone.kind in ("DEMAND", "BULL_OB", "BULL_FVG")
    bearish = zone.kind in ("SUPPLY", "BEAR_OB", "BEAR_FVG")
    width = zone.high - zone.low
    state = "ACTIVE"
    first_mitigation = None
    last_mitigation = None
    touches = 0
    max_fill_ratio = 0.0
    invalidation_time = None
    lifecycle = []
    for candle in candles:
        if _time(candle.time) <= _time(known):
            continue
        overlaps = candle.low <= zone.high and candle.high >= zone.low
        if overlaps:
            touches += 1
            if first_mitigation is None:
                first_mitigation = candle.time
                state = "MITIGATED"
                lifecycle.append({"event": "FIRST_TOUCH", "time": candle.time})
            last_mitigation = candle.time
            if width > 0:
                if bullish:
                    penetration = max(0.0, min(width, zone.high - candle.low))
                elif bearish:
                    penetration = max(0.0, min(width, candle.high - zone.low))
                else:
                    penetration = 0.0
                max_fill_ratio = max(max_fill_ratio, penetration / width)
        invalid = ((bullish and candle.close < zone.low)
                   or (bearish and candle.close > zone.high))
        if invalid:
            state = "INVALIDATED"
            invalidation_time = candle.time
            lifecycle.append({"event": "INVALIDATED", "time": candle.time})
            break
    fill_status = ("INVALIDATED" if state == "INVALIDATED" else
                   "UNTOUCHED" if touches == 0 else
                   "FULLY_PENETRATED" if max_fill_ratio >= 1.0 else
                   "PARTIALLY_FILLED")
    bars_since_confirmation = sum(
        1 for candle in candles if _time(candle.time) > _time(known)
    )
    return {
        **asdict(zone),
        "invalidated": state == "INVALIDATED",
        "touches": touches,
        "state": state,
        "fill_status": fill_status,
        "bars_since_confirmation": bars_since_confirmation,
        "first_mitigation": first_mitigation,
        "last_mitigation": last_mitigation,
        "max_fill_ratio": round(max_fill_ratio, 4),
        "invalidation_time": invalidation_time,
        "lifecycle": lifecycle,
        "fill_ratio_basis": "OHLC range penetration estimate; not volume-based.",
    }



def _zone_relationships(zones: list[dict]) -> list[dict]:
    """Describe overlapping live zones without inventing a probability score."""
    bullish_kinds = {"DEMAND", "BULL_OB", "BULL_FVG"}
    bearish_kinds = {"SUPPLY", "BEAR_OB", "BEAR_FVG"}
    relationships = []
    eligible = [(index, zone) for index, zone in enumerate(zones)
                if zone.get("state") != "INVALIDATED"]
    for offset, (left_index, left) in enumerate(eligible):
        for right_index, right in eligible[offset + 1:]:
            overlap_low = max(left["low"], right["low"])
            overlap_high = min(left["high"], right["high"])
            overlap = overlap_high - overlap_low
            if overlap <= 0:
                continue
            left_kind, right_kind = left["kind"], right["kind"]
            if left_kind in bullish_kinds and right_kind in bullish_kinds:
                relationship = "BULLISH_CONFLUENCE"
            elif left_kind in bearish_kinds and right_kind in bearish_kinds:
                relationship = "BEARISH_CONFLUENCE"
            else:
                relationship = "DIRECTIONAL_CONFLICT"
            narrower = min(left["high"] - left["low"], right["high"] - right["low"])
            overlap_ratio = overlap / narrower if narrower > 0 else 0.0
            relationships.append({
                "left_zone_index": left_index,
                "right_zone_index": right_index,
                "relationship": relationship,
                "overlap_low": round(overlap_low, 2),
                "overlap_high": round(overlap_high, 2),
                "overlap_ratio": round(min(1.0, overlap_ratio), 4),
            })
    return relationships


def _protected_swing_levels(highs: list[tuple[int, float]],
                            lows: list[tuple[int, float]],
                            candles: list[Candle],
                            prior_direction: str) -> dict:
    """Return causally confirmed protected pivots for an established trend.

    In an uptrend, the protected low is the latest confirmed swing low formed
    before the latest confirmed swing high. In a downtrend, the protected high
    is the latest confirmed swing high formed before the latest swing low.
    Neutral/ambiguous structure deliberately has no protected level.
    """
    if prior_direction not in ("BULLISH", "BEARISH") or not highs or not lows:
        return {"direction": prior_direction, "protected_high": None,
                "protected_low": None, "status": "UNAVAILABLE"}
    latest_high_index = highs[-1][0]
    latest_low_index = lows[-1][0]
    if prior_direction == "BULLISH":
        previous_high_index = highs[-2][0] if len(highs) >= 2 else -1
        candidates = [(index, price) for index, price in lows
                      if previous_high_index < index < latest_high_index]
        if not candidates:
            return {"direction": prior_direction, "protected_high": None,
                    "protected_low": None, "status": "UNAVAILABLE"}
        index, price = candidates[-1]
        confirmed_index = index + 2
        return {"direction": prior_direction, "protected_high": None,
                "protected_low": {"price": round(price, 2),
                                  "formed_at": candles[index].time,
                                  "confirmed_at": candles[confirmed_index].time},
                "status": "READY"}
    previous_low_index = lows[-2][0] if len(lows) >= 2 else -1
    candidates = [(index, price) for index, price in highs
                  if previous_low_index < index < latest_low_index]
    if not candidates:
        return {"direction": prior_direction, "protected_high": None,
                "protected_low": None, "status": "UNAVAILABLE"}
    index, price = candidates[-1]
    confirmed_index = index + 2
    return {"direction": prior_direction,
            "protected_high": {"price": round(price, 2),
                               "formed_at": candles[index].time,
                               "confirmed_at": candles[confirmed_index].time},
            "protected_low": None, "status": "READY"}


def _structure_break_kind(break_direction: str, prior_direction: str) -> str:
    if break_direction == "BULLISH":
        return ("BULLISH_BOS" if prior_direction == "BULLISH" else
                "BULLISH_CHOCH" if prior_direction == "BEARISH" else
                "BULLISH_STRUCTURE_BREAK")
    if break_direction == "BEARISH":
        return ("BEARISH_BOS" if prior_direction == "BEARISH" else
                "BEARISH_CHOCH" if prior_direction == "BULLISH" else
                "BEARISH_STRUCTURE_BREAK")
    raise ValueError("break_direction must be BULLISH or BEARISH")


def _multi_timeframe_alignment(timeframes: dict) -> dict:
    directions = {
        timeframe: item.get("structure", {}).get("prior_direction", "NEUTRAL")
        for timeframe, item in sorted(timeframes.items())
        if item.get("status") == "READY"
    }
    values = list(directions.values())
    if len(values) < 2 or any(value == "NEUTRAL" for value in values):
        status, bias = "INSUFFICIENT", "UNAVAILABLE"
    elif all(value == "BULLISH" for value in values):
        status, bias = "ALIGNED", "BULLISH"
    elif all(value == "BEARISH" for value in values):
        status, bias = "ALIGNED", "BEARISH"
    else:
        status, bias = "DISAGREEMENT", "MIXED"
    return {
        "status": status,
        "bias": bias,
        "timeframe_directions": directions,
        "timeframes_observed": len(directions),
        "rule": "Requires at least two non-neutral supplied timeframes; no missing timeframe is inferred.",
    }


def analyze_liquidity_structure(candles_by_timeframe: dict) -> dict:
    """Build multi-timeframe liquidity, structure, zone lifecycle and trap context."""
    if not isinstance(candles_by_timeframe, dict) or not candles_by_timeframe:
        return {"status": "UNAVAILABLE", "research_only": True,
                "reason": "No timeframe candle archive supplied."}
    allowed = {"M5", "M15", "H1", "H4"}
    if any(tf not in allowed or not _valid_timeframe_candles(rows, tf)
           for tf, rows in candles_by_timeframe.items()):
        return {"status": "UNAVAILABLE", "research_only": True,
                "reason": "Invalid, insufficient, non-chronological, or timeframe-misaligned closed candles."}
    output = {}
    for timeframe, candles in sorted(candles_by_timeframe.items()):
        current_atr = atr(candles)
        if current_atr is None or not isfinite(current_atr) or current_atr <= 0:
            output[timeframe] = {"status": "UNAVAILABLE", "reason": "ATR warm-up unavailable."}
            continue
        tolerance = max(current_atr * 0.15, 0.01)
        highs, lows = swing_points(candles, left=2, right=2)
        levels = []
        for index, price in highs[-20:]:
            confirmed = candles[index + 2].time
            levels.append(_level("BUY_SIDE", price, "CONFIRMED_SWING_HIGH",
                                 timeframe, candles[index].time, confirmed))
        for index, price in lows[-20:]:
            confirmed = candles[index + 2].time
            levels.append(_level("SELL_SIDE", price, "CONFIRMED_SWING_LOW",
                                 timeframe, candles[index].time, confirmed))
        for price in equal_levels(highs[-20:], tolerance)[-10:]:
            members = [(index, value) for index, value in highs[-20:]
                       if abs(value - price) <= tolerance]
            confirmed_index = max((index + 2 for index, _ in members), default=len(candles) - 1)
            confirmed_time = candles[min(confirmed_index, len(candles) - 1)].time
            levels.append(_level("BUY_SIDE", price, "EQH_CLUSTER", timeframe,
                                 confirmed_time, confirmed_time))
        for price in equal_levels(lows[-20:], tolerance)[-10:]:
            members = [(index, value) for index, value in lows[-20:]
                       if abs(value - price) <= tolerance]
            confirmed_index = max((index + 2 for index, _ in members), default=len(candles) - 1)
            confirmed_time = candles[min(confirmed_index, len(candles) - 1)].time
            levels.append(_level("SELL_SIDE", price, "EQL_CLUSTER", timeframe,
                                 confirmed_time, confirmed_time))
        # Previous UTC calendar-day extremes are mapped only when a distinct
        # prior date exists. Broker-session PDH/PDL semantics are not attested,
        # so these are deliberately not labelled as trading-session highs/lows.
        latest_day = _time(candles[-1].time).date()
        prior_days = sorted({_time(c.time).date() for c in candles
                             if _time(c.time).date() < latest_day})
        if prior_days:
            prior = [c for c in candles if _time(c.time).date() == prior_days[-1]]
            levels.extend([
                _level("BUY_SIDE", max(c.high for c in prior), "PREVIOUS_UTC_DAY_HIGH", timeframe,
                       prior[-1].time),
                _level("SELL_SIDE", min(c.low for c in prior), "PREVIOUS_UTC_DAY_LOW", timeframe,
                       prior[-1].time),
            ])
        lifecycle = [_level_lifecycle(candles, item, tolerance) for item in levels]
        active = [x for x in lifecycle if x["state"] == "ACTIVE"]
        sweeps = [x for x in lifecycle if x["state"] == "SWEPT_RECLAIMED"]
        broken = [x for x in lifecycle if x["state"] == "BROKEN_ACCEPTED"]
        reclaimed_breaks = [x for x in lifecycle if x["state"] == "BREAK_RECLAIMED"]

        # Structure uses the latest confirmed swing as the protected reference.
        # BOS/CHoCH labels are conditional OHLC descriptions, not order-flow facts.
        last = candles[-1]
        latest_high = highs[-1] if highs else None
        latest_low = lows[-1] if lows else None
        previous_direction = "NEUTRAL"
        if len(highs) >= 2 and len(lows) >= 2:
            previous_direction = ("BULLISH" if highs[-1][1] > highs[-2][1]
                                  and lows[-1][1] > lows[-2][1] else
                                  "BEARISH" if highs[-1][1] < highs[-2][1]
                                  and lows[-1][1] < lows[-2][1] else "NEUTRAL")
        protected_swings = _protected_swing_levels(highs, lows, candles, previous_direction)
        structure_events = []
        if latest_high and last.close > latest_high[1]:
            structure_events.append({"kind": _structure_break_kind("BULLISH", previous_direction),
                                     "level": round(latest_high[1], 2),
                                     "time": last.time, "close_confirmed": True,
                                     "reference": "LATEST_CONFIRMED_SWING_HIGH"})
        if latest_low and last.close < latest_low[1]:
            structure_events.append({"kind": _structure_break_kind("BEARISH", previous_direction),
                                     "level": round(latest_low[1], 2),
                                     "time": last.time, "close_confirmed": True,
                                     "reference": "LATEST_CONFIRMED_SWING_LOW"})
        protected_low = protected_swings.get("protected_low")
        protected_high = protected_swings.get("protected_high")
        if protected_low and last.close < protected_low["price"]:
            structure_events.append({"kind": "BULLISH_PROTECTED_LOW_BREACHED",
                                     "level": protected_low["price"], "time": last.time,
                                     "close_confirmed": True,
                                     "protected_level_confirmed_at": protected_low["confirmed_at"]})
        if protected_high and last.close > protected_high["price"]:
            structure_events.append({"kind": "BEARISH_PROTECTED_HIGH_BREACHED",
                                     "level": protected_high["price"], "time": last.time,
                                     "close_confirmed": True,
                                     "protected_level_confirmed_at": protected_high["confirmed_at"]})

        zones = detect_supply_demand_zones(candles, timeframe, current_atr)
        zones += detect_order_blocks(candles, timeframe, current_atr)
        zones += detect_fvg(candles, timeframe)
        zone_states = [_zone_lifecycle(candles, zone) for zone in zones[-60:]]
        zone_relationships = _zone_relationships(zone_states)
        traps = []
        for event in sweeps:
            side = "BEARISH_TRAP" if event["kind"] == "BUY_SIDE" else "BULLISH_TRAP"
            traps.append({"kind": side, "level": event["price"],
                          "time": event["sweep"]["time"],
                          "basis": "Wick-through then close back across confirmed level"})
        for event in broken:
            traps.append({"kind": "ACCEPTED_BREAK_PENDING_FOLLOW_THROUGH", "level": event["price"],
                          "time": event["break"]["time"],
                          "basis": "One close beyond level; sustained acceptance not established"})
        for event in reclaimed_breaks:
            traps.append({"kind": "FAILED_BREAK_RECLAIMED", "level": event["price"],
                          "time": event["break"]["time"],
                          "reclaimed_at": event["break"]["reclaimed_at"],
                          "basis": "A later close returned back across the broken level"})
        output[timeframe] = {
            "status": "READY", "last_closed_candle": last.time,
            "atr14_sma": round(current_atr, 5),
            "liquidity": {"levels": lifecycle, "active_count": len(active),
                          "swept_count": len(sweeps), "accepted_break_count": len(broken),
                          "failed_break_count": len(reclaimed_breaks)},
            "structure": {"prior_direction": previous_direction,
                          "latest_confirmed_swing_high": round(latest_high[1], 2) if latest_high else None,
                          "latest_confirmed_swing_low": round(latest_low[1], 2) if latest_low else None,
                          "protected_swings": protected_swings,
                          "events": structure_events},
            "zones": zone_states, "zone_relationships": zone_relationships,
            "trap_hypotheses": traps,
            "limitations": ["OHLC-derived hypotheses only; no order-book or broker positioning data.",
                            "Swing levels become known only after the right-side confirmation bars close.",
                            "A close beyond a level is not proof of sustained acceptance.",
                            "Research-only; no entry, probability, or execution authorization."]
        }
    if not output or any(item.get("status") != "READY" for item in output.values()):
        return {"status": "UNAVAILABLE", "research_only": True, "actionable": False,
                "timeframes": output,
                "reason": "At least one supplied timeframe lacks sufficient valid ATR-ready history; partial alignment is not asserted."}
    return {"status": "READY", "research_only": True, "actionable": False,
            "timeframes": output,
            "multi_timeframe_alignment": _multi_timeframe_alignment(output),
            "summary": "Liquidity and structure hypotheses generated from validated closed candles only."}
