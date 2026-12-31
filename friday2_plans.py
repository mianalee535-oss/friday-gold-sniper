"""Deterministic Plan A liquidity-sweep reversal detector.

Consumes closed, chronological candles only. It emits analysis candidates, never orders.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from friday2_core import Candle, equal_levels, swing_points


def _valid_candles(candles: list[Candle]) -> bool:
    if not isinstance(candles, list) or len(candles) < 4:
        return False
    previous = None
    for candle in candles:
        if not isinstance(candle, Candle) or not isinstance(candle.time, str):
            return False
        values = (candle.open, candle.high, candle.low, candle.close)
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and v == v and abs(v) != float("inf") and v > 0 for v in values):
            return False
        if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close):
            return False
        if candle.low > candle.high:
            return False
        try:
            stamp = datetime.fromisoformat(candle.time.replace("Z", "+00:00"))
        except ValueError:
            return False
        if stamp.tzinfo is None or (previous is not None and stamp <= previous):
            return False
        previous = stamp
    return True


def _automatic_liquidity_levels(prior: list[Candle], tolerance: float) -> list[dict]:
    """Derive levels strictly from candles preceding the sweep candle."""
    if len(prior) < 10:
        return []
    highs, lows = swing_points(prior)
    levels = [
        {"kind": "SELL_SIDE", "price": round(price, 2), "source": "CONFIRMED_SWING_LOW"}
        for _, price in lows
    ]
    levels += [
        {"kind": "BUY_SIDE", "price": round(price, 2), "source": "CONFIRMED_SWING_HIGH"}
        for _, price in highs
    ]
    levels += [
        {"kind": "SELL_SIDE", "price": round(price, 2), "source": "EQL"}
        for price in equal_levels(lows, tolerance)
    ]
    levels += [
        {"kind": "BUY_SIDE", "price": round(price, 2), "source": "EQH"}
        for price in equal_levels(highs, tolerance)
    ]
    # Include the rolling 60-candle extremes as explicit liquidity references.
    window = prior[-60:]
    levels.extend([
        {"kind": "SELL_SIDE", "price": round(min(c.low for c in window), 2),
         "source": "ROLLING_60_LOW"},
        {"kind": "BUY_SIDE", "price": round(max(c.high for c in window), 2),
         "source": "ROLLING_60_HIGH"},
    ])
    unique = {}
    for item in levels:
        key = (item["kind"], item["price"])
        unique.setdefault(key, item)
    return list(unique.values())


def detect_plan_a(candles: list[Candle], atr_value: float,
                  levels: Optional[list[dict]] = None,
                  min_body_fraction: float = 0.50,
                  min_body_atr: float = 0.45) -> dict:
    """Confirm sweep candle followed by a strong displacement candle.

    BUY: sell-side liquidity is wicked through and reclaimed, then next candle
    closes bullish beyond the sweep candle high. SELL is the inverse.
    Sweep alone never qualifies. No retest is required for Plan A.
    """
    if not _valid_candles(candles):
        return {"status": "WAIT", "plan": "A", "reason": "Invalid or insufficient closed candles"}
    if (not isinstance(atr_value, (int, float)) or isinstance(atr_value, bool)
            or atr_value <= 0 or atr_value != atr_value or abs(atr_value) == float("inf")):
        return {"status": "WAIT", "plan": "A", "reason": "Invalid ATR value"}
    if (not isinstance(min_body_fraction, (int, float)) or isinstance(min_body_fraction, bool)
            or not 0.5 <= min_body_fraction <= 1.0
            or not isinstance(min_body_atr, (int, float)) or isinstance(min_body_atr, bool)
            or min_body_atr <= 0):
        return {"status": "WAIT", "plan": "A", "reason": "Invalid displacement thresholds"}

    sweep, displacement = candles[-2], candles[-1]
    prior = candles[max(0, len(candles) - 62):-2]
    tolerance = max(float(atr_value) * 0.15, 0.01)
    candidates = _automatic_liquidity_levels(prior, tolerance) if levels is None else levels
    if not isinstance(candidates, list):
        return {"status": "WAIT", "plan": "A", "reason": "Liquidity levels must be a list"}

    body = abs(displacement.close - displacement.open)
    candle_range = displacement.high - displacement.low
    if candle_range <= 0:
        return {"status": "WAIT", "plan": "A", "reason": "Displacement candle has no range"}
    body_fraction = body / candle_range
    if body < float(atr_value) * float(min_body_atr) or body_fraction < float(min_body_fraction):
        return {"status": "WAIT", "plan": "A",
                "reason": "Sweep found but next candle lacks strong displacement"}

    confirmed = []
    for level in candidates:
        if not isinstance(level, dict) or level.get("kind") not in ("SELL_SIDE", "BUY_SIDE"):
            continue
        price = level.get("price")
        if (not isinstance(price, (int, float)) or isinstance(price, bool)
                or price <= 0 or price != price or abs(price) == float("inf")):
            continue
        source = str(level.get("source", "SUPPLIED_LEVEL"))
        if (sweep.low < price - tolerance and sweep.close > price
                and displacement.close > displacement.open
                and displacement.close > sweep.high):
            confirmed.append({"direction": "BUY", "level": round(float(price), 2),
                              "source": source, "sweep_extreme": sweep.low})
        if (sweep.high > price + tolerance and sweep.close < price
                and displacement.close < displacement.open
                and displacement.close < sweep.low):
            confirmed.append({"direction": "SELL", "level": round(float(price), 2),
                              "source": source, "sweep_extreme": sweep.high})

    if not confirmed:
        return {"status": "WAIT", "plan": "A",
                "reason": "No complete sweep-and-displacement confirmation on latest closed candles"}
    # Conflicting directions at the same decision point are ambiguous; fail closed.
    directions = {item["direction"] for item in confirmed}
    if len(directions) != 1:
        return {"status": "NO_TRADE", "plan": "A",
                "reason": "Conflicting liquidity sweep directions"}
    selected = max(confirmed, key=lambda item: item["level"]) if "BUY" in directions else min(
        confirmed, key=lambda item: item["level"])
    return {
        "status": "CANDIDATE",
        "plan": "A",
        "direction": selected["direction"],
        "liquidity_level": selected["level"],
        "level_source": selected["source"],
        "sweep_candle": sweep.time,
        "displacement_candle": displacement.time,
        "sweep_extreme": round(selected["sweep_extreme"], 2),
        "displacement_body": round(body, 3),
        "displacement_body_fraction": round(body_fraction, 3),
        "atr": round(float(atr_value), 3),
        "requires_retest": False,
        "note": "Closed-candle reversal candidate only; global risk/news/session filters still required.",
    }


def analyze_plan_a_setup(candles_by_timeframe: dict[str, list[Candle]],
                         now: datetime,
                         seen_signal_ids: Optional[list[str]] = None,
                         max_stop_points: float = 11.0) -> dict:
    """Run Plan A through MTF bias, structural stop, opposing-zone and lifecycle gates.

    This is an independent strategy engine. It emits a candidate only after all
    gates pass and never places or modifies an order.
    """
    from friday2_core import atr, ema, detect_supply_demand_zones, detect_order_blocks, risk_gate, signal_lifecycle

    if not isinstance(now, datetime) or now.tzinfo is None:
        return {"status": "WAIT", "plan": "A", "reason": "Timezone-aware current time required"}
    if not isinstance(candles_by_timeframe, dict):
        return {"status": "WAIT", "plan": "A", "reason": "Timeframe candle map is invalid"}
    if any(tf not in candles_by_timeframe or not isinstance(candles_by_timeframe[tf], list)
           for tf in ("M5", "M15", "H1")):
        return {"status": "WAIT", "plan": "A", "reason": "M5, M15 and H1 candles are required"}
    m5, m15, h1 = (candles_by_timeframe[tf] for tf in ("M5", "M15", "H1"))
    if any(len(rows) < 21 for rows in (m5, m15, h1)):
        return {"status": "WAIT", "plan": "A", "reason": "At least 21 closed candles per timeframe are required"}
    if not all(_valid_candles(rows) for rows in (m5, m15, h1)):
        return {"status": "WAIT", "plan": "A", "reason": "Timeframe candles failed chronology/OHLC validation"}
    try:
        if any(datetime.fromisoformat(rows[-1].time.replace("Z", "+00:00")) > now
               for rows in (m5, m15, h1)):
            return {"status": "WAIT", "plan": "A", "reason": "Future-dated timeframe candle rejected"}
    except (TypeError, ValueError):
        return {"status": "WAIT", "plan": "A", "reason": "Invalid timeframe candle timestamp"}
    if (not isinstance(max_stop_points, (int, float)) or isinstance(max_stop_points, bool)
            or max_stop_points <= 0 or max_stop_points != max_stop_points
            or abs(max_stop_points) == float("inf")):
        return {"status": "WAIT", "plan": "A", "reason": "Invalid maximum stop configuration"}

    m5_atr, m15_atr = atr(m5), atr(m15)
    m15_ema, h1_ema = ema([c.close for c in m15], 20), ema([c.close for c in h1], 20)
    m15_prev, h1_prev = ema([c.close for c in m15[:-1]], 20), ema([c.close for c in h1[:-1]], 20)
    if None in (m5_atr, m15_atr, m15_ema, h1_ema, m15_prev, h1_prev):
        return {"status": "WAIT", "plan": "A", "reason": "ATR/EMA calculations are not ready"}
    bullish = m15[-1].close > m15_ema and h1[-1].close > h1_ema and m15_ema > m15_prev and h1_ema > h1_prev
    bearish = m15[-1].close < m15_ema and h1[-1].close < h1_ema and m15_ema < m15_prev and h1_ema < h1_prev
    if not bullish and not bearish:
        return {"status": "WAIT", "plan": "A",
                "reason": "M15/H1 trend and EMA20 slope are not aligned"}

    detected = detect_plan_a(m5, m5_atr)
    if detected.get("status") != "CANDIDATE":
        return detected
    direction = detected["direction"]
    if (direction == "BUY" and not bullish) or (direction == "SELL" and not bearish):
        return {"status": "WAIT", "plan": "A", "reason": "Plan A direction conflicts with M15/H1 bias",
                "detected_direction": direction,
                "bias": "BULLISH" if bullish else "BEARISH"}

    entry = m5[-1].close
    invalidation = detected["sweep_extreme"]
    stop = round(invalidation - 0.01, 2) if direction == "BUY" else round(invalidation + 0.01, 2)
    risk = abs(entry - stop)
    if risk <= 0 or risk > max_stop_points:
        return {"status": "WAIT", "plan": "A", "reason": "Sweep-anchored stop violates risk cap",
                "risk_points": round(risk, 3), "max_stop_points": max_stop_points}
    if risk < max(0.50, m5_atr * 0.35):
        return {"status": "WAIT", "plan": "A", "reason": "Sweep-anchored stop is below volatility-aware minimum",
                "risk_points": round(risk, 3)}

    target1 = round(entry + risk * 1.5, 2) if direction == "BUY" else round(entry - risk * 1.5, 2)
    if direction == "BUY":
        opposing = [z for z in detect_supply_demand_zones(m15, "M15", m15_atr)
                    if z.kind == "SUPPLY" and not z.invalidated and z.low > entry]
        opposing += [z for z in detect_order_blocks(m15, "M15", m15_atr)
                     if z.kind == "BEAR_OB" and not z.invalidated and z.low > entry]
        nearest = min(opposing, key=lambda z: z.low) if opposing else None
    else:
        opposing = [z for z in detect_supply_demand_zones(m15, "M15", m15_atr)
                    if z.kind == "DEMAND" and not z.invalidated and z.high < entry]
        opposing += [z for z in detect_order_blocks(m15, "M15", m15_atr)
                     if z.kind == "BULL_OB" and not z.invalidated and z.high < entry]
        nearest = max(opposing, key=lambda z: z.high) if opposing else None

    gate = risk_gate(direction, entry, stop, target1, m5_atr,
                     opposing_zone=nearest, max_stop_points=max_stop_points)
    if gate.status != "READY":
        return {"status": gate.status, "plan": "A", "reason": gate.reason,
                "direction": direction, "risk_gate": gate.to_dict()}
    signal = {
        "symbol": "XAUUSD", "timeframe": "M5", "direction": direction,
        "entry": gate.entry, "stop": gate.stop, "target1": gate.target1,
        "target2": gate.target2, "candle_time": m5[-1].time,
    }
    lifecycle = signal_lifecycle(signal, now, seen_signal_ids)
    if lifecycle["status"] != "VALID":
        return {"status": lifecycle["status"], "plan": "A",
                "reason": lifecycle["reason"], "signal": signal}
    return {
        **detected,
        "status": "CANDIDATE",
        "signal": signal,
        "signal_id": lifecycle["signal_id"],
        "bias": {"M15": "BULLISH" if bullish else "BEARISH",
                 "H1": "BULLISH" if bullish else "BEARISH"},
        "risk_gate": gate.to_dict(),
        "note": "Plan A passed MTF, sweep-stop, opposing-zone and lifecycle gates; alert candidate only.",
    }
