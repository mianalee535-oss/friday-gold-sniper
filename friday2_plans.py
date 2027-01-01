"""Deterministic Plan A liquidity-sweep reversal detector.

Consumes closed, chronological candles only. It emits analysis candidates, never orders.
"""
from __future__ import annotations

from datetime import datetime
from math import isfinite
from typing import Optional

from friday2_core import Candle, Zone, equal_levels, swing_points

# Internal marker used only after the replay adapter validates complete archives.
_REPLAY_VALIDATION_TOKEN = object()


class _PlanBSwingCache:
    """Immutable swing index sorted by price for causal range queries."""

    __slots__ = ("highs_by_price", "lows_by_price")

    def __init__(self, swings):
        highs, lows = swings
        self.highs_by_price = tuple(sorted((price, index) for index, price in highs))
        self.lows_by_price = tuple(sorted((price, index) for index, price in lows))


def _build_plan_b_swing_cache(candles):
    """Build the trusted replay cache once for the complete validated archive."""
    return _PlanBSwingCache(swing_points(candles))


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



def _resolve_mtf_ema_values(m15: list[Candle], h1: list[Candle],
                            precomputed=None, validation_token=None):
    """Resolve current/previous EMA20 values, optionally from trusted replay cache."""
    from friday2_core import ema
    if precomputed is None:
        return (
            ema([c.close for c in m15], 20),
            ema([c.close for c in m15[:-1]], 20),
            ema([c.close for c in h1], 20),
            ema([c.close for c in h1[:-1]], 20),
        )
    if validation_token is not _REPLAY_VALIDATION_TOKEN or not isinstance(precomputed, dict):
        return None
    values = []
    try:
        for timeframe in ("M15", "H1"):
            pair = precomputed[timeframe]
            if not isinstance(pair, tuple) or len(pair) != 2:
                return None
            for value in pair:
                if value is not None and (
                    not isinstance(value, (int, float)) or isinstance(value, bool)
                    or value != value or abs(value) == float("inf")
                ):
                    return None
                values.append(value)
    except (KeyError, TypeError):
        return None
    return values[0], values[1], values[2], values[3]


def detect_plan_c(candles: list[Candle],
                  range_start: str = "08:00",
                  range_end: str = "12:00",
                  timezone_name: str = "Asia/Muscat",
                  edge_tolerance: float = 0.30,
                  min_range_points: float = 1.0,
                  max_range_points: float = 20.0,
                  expected_interval_minutes: Optional[int] = None,
                  _validation_token=None) -> dict:
    """Detect a closed-candle rejection from the completed Asian session range.

    The range is built from candles whose local start times fall in
    [range_start, range_end). Entries are considered only after range_end.
    BUY requires a bullish lower-edge rejection; SELL requires a bearish
    upper-edge rejection. This detector is analysis-only, not execution.
    """
    from datetime import time as wall_time
    from zoneinfo import ZoneInfo

    if (_validation_token is not _REPLAY_VALIDATION_TOKEN and not _valid_candles(candles)):
        return {"status": "WAIT", "plan": "C", "reason": "Invalid or insufficient closed candles"}
    try:
        start_parts = [int(x) for x in range_start.split(":")]
        end_parts = [int(x) for x in range_end.split(":")]
        if (len(start_parts) != 2 or len(end_parts) != 2
                or not 0 <= start_parts[0] <= 23 or not 0 <= start_parts[1] <= 59
                or not 0 <= end_parts[0] <= 23 or not 0 <= end_parts[1] <= 59):
            raise ValueError
        start_time, end_time = wall_time(*start_parts), wall_time(*end_parts)
        tz = ZoneInfo(timezone_name)
    except (ValueError, TypeError, KeyError):
        return {"status": "WAIT", "plan": "C", "reason": "Invalid session time or timezone"}
    if start_time >= end_time:
        return {"status": "WAIT", "plan": "C", "reason": "Session start must precede session end"}
    numeric = (edge_tolerance, min_range_points, max_range_points)
    if any(not isinstance(v, (int, float)) or isinstance(v, bool)
           or v != v or abs(v) == float("inf") for v in numeric):
        return {"status": "WAIT", "plan": "C", "reason": "Invalid range thresholds"}
    if edge_tolerance < 0 or min_range_points <= 0 or max_range_points < min_range_points:
        return {"status": "WAIT", "plan": "C", "reason": "Invalid range threshold configuration"}

    latest_stamp = datetime.fromisoformat(candles[-1].time.replace("Z", "+00:00")).astimezone(tz)
    if latest_stamp.timetz().replace(tzinfo=None) < end_time:
        return {"status": "WAIT", "plan": "C", "reason": "Asian range has not completed yet"}
    session_rows = []
    # Candles are already validated as strictly chronological. Walk backward
    # only through the latest local calendar day and stop at its boundary;
    # older history cannot belong to this completed session. Reverse once to
    # restore the original chronological order used by interval validation.
    for candle in reversed(candles):
        local = datetime.fromisoformat(candle.time.replace("Z", "+00:00")).astimezone(tz)
        if local.date() < latest_stamp.date():
            break
        if local.date() == latest_stamp.date() and start_time <= local.timetz().replace(tzinfo=None) < end_time:
            session_rows.append(candle)
    session_rows.reverse()
    if len(session_rows) < 4:
        return {"status": "WAIT", "plan": "C", "reason": "At least four closed candles are required inside the Asian range"}
    if expected_interval_minutes is not None:
        if (not isinstance(expected_interval_minutes, int)
                or isinstance(expected_interval_minutes, bool)
                or expected_interval_minutes <= 0
                or (4 * 60) % expected_interval_minutes != 0):
            return {"status": "WAIT", "plan": "C", "reason": "Invalid expected candle interval"}
        expected_count = (4 * 60) // expected_interval_minutes
        if len(session_rows) != expected_count:
            return {"status": "WAIT", "plan": "C",
                    "reason": "Asian range candle count is incomplete",
                    "expected_candles": expected_count, "actual_candles": len(session_rows)}
        stamps = [datetime.fromisoformat(c.time.replace("Z", "+00:00")) for c in session_rows]
        step_seconds = expected_interval_minutes * 60
        if any((right - left).total_seconds() != step_seconds
               for left, right in zip(stamps, stamps[1:])):
            return {"status": "WAIT", "plan": "C", "reason": "Gap or irregular interval inside Asian range"}
    range_high = max(c.high for c in session_rows)
    range_low = min(c.low for c in session_rows)
    width = range_high - range_low
    if width < min_range_points or width > max_range_points:
        return {"status": "WAIT", "plan": "C", "reason": "Asian range width is outside configured limits",
                "range_points": round(width, 3)}
    latest = candles[-1]
    if datetime.fromisoformat(latest.time.replace("Z", "+00:00")).astimezone(tz).date() != latest_stamp.date():
        return {"status": "WAIT", "plan": "C", "reason": "Latest candle is not on the range session date"}
    if latest.close > range_high or latest.close < range_low:
        return {"status": "INACTIVE", "plan": "C",
                "reason": "Asian range breakout confirmed; Plan C is deactivated",
                "breakout_direction": "UP" if latest.close > range_high else "DOWN",
                "next_plan_eligible": "B",
                "range_high": round(range_high, 2), "range_low": round(range_low, 2)}
    body = abs(latest.close - latest.open)
    lower_wick = min(latest.open, latest.close) - latest.low
    upper_wick = latest.high - max(latest.open, latest.close)
    midpoint = (range_high + range_low) / 2.0
    if (latest.low <= range_low + edge_tolerance and latest.close > range_low
            and latest.close < midpoint and latest.close > latest.open
            and lower_wick >= max(body, 0.01)):
        return {
            "status": "CANDIDATE", "plan": "C", "direction": "BUY",
            "entry": round(latest.close, 2), "range_high": round(range_high, 2),
            "range_low": round(range_low, 2), "range_midpoint": round(midpoint, 2),
            "target1": round(midpoint, 2), "invalidation": round(latest.low, 2),
            "range_points": round(width, 3), "range_candles": len(session_rows),
            "rejection_candle": latest.time, "session_date": latest_stamp.date().isoformat(),
            "session_timezone": timezone_name,
            "note": "Asian lower-edge rejection candidate; stop/risk, MTF and global gates still required."
        }
    if (latest.high >= range_high - edge_tolerance and latest.close < range_high
            and latest.close > midpoint and latest.close < latest.open
            and upper_wick >= max(body, 0.01)):
        return {
            "status": "CANDIDATE", "plan": "C", "direction": "SELL",
            "entry": round(latest.close, 2), "range_high": round(range_high, 2),
            "range_low": round(range_low, 2), "range_midpoint": round(midpoint, 2),
            "target1": round(midpoint, 2), "invalidation": round(latest.high, 2),
            "range_points": round(width, 3), "range_candles": len(session_rows),
            "rejection_candle": latest.time, "session_date": latest_stamp.date().isoformat(),
            "session_timezone": timezone_name,
            "note": "Asian upper-edge rejection candidate; stop/risk, MTF and global gates still required."
        }
    return {"status": "WAIT", "plan": "C",
            "reason": "No confirmed Asian range-edge rejection on latest closed candle",
            "range_high": round(range_high, 2), "range_low": round(range_low, 2),
            "range_midpoint": round(midpoint, 2), "range_points": round(width, 3)}

def detect_plan_a(candles: list[Candle], atr_value: float,
                  levels: Optional[list[dict]] = None,
                  min_body_fraction: float = 0.50,
                  min_body_atr: float = 0.45,
                  _validation_token=None) -> dict:
    """Confirm sweep candle followed by a strong displacement candle.

    BUY: sell-side liquidity is wicked through and reclaimed, then next candle
    closes bullish beyond the sweep candle high. SELL is the inverse.
    Sweep alone never qualifies. No retest is required for Plan A.
    """
    if (_validation_token is not _REPLAY_VALIDATION_TOKEN and not _valid_candles(candles)):
        return {"status": "WAIT", "plan": "A", "reason": "Invalid or insufficient closed candles"}
    if (not isinstance(atr_value, (int, float)) or isinstance(atr_value, bool)
            or atr_value <= 0 or atr_value != atr_value or abs(atr_value) == float("inf")):
        return {"status": "WAIT", "plan": "A", "reason": "Invalid ATR value"}
    if (not isinstance(min_body_fraction, (int, float)) or isinstance(min_body_fraction, bool)
            or not 0.5 <= min_body_fraction <= 1.0
            or not isinstance(min_body_atr, (int, float)) or isinstance(min_body_atr, bool)
            or not isfinite(min_body_fraction) or not isfinite(min_body_atr)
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


def _nearest_plan_a_opposing_zone(candles: list[Candle], timeframe: str,
                                    atr_value: float, direction: str, entry: float):
    """Return only the nearest valid opposing zone using suffix invalidation indexes.

    This is equivalent to building every demand/supply and order-block Zone and
    then selecting the nearest valid opposing one, but avoids rescanning every
    zone's entire post-confirmation candle tail on each replay decision.
    Touch counts are intentionally omitted because Plan A's risk gate does not
    consume them.
    """
    if atr_value <= 0 or direction not in ("BUY", "SELL"):
        return None
    count = len(candles)
    suffix_max_close = [0.0] * (count + 1)
    suffix_min_close = [float("inf")] * (count + 1)
    for i in range(count - 1, -1, -1):
        close = candles[i].close
        suffix_max_close[i] = max(close, suffix_max_close[i + 1])
        suffix_min_close[i] = min(close, suffix_min_close[i + 1])

    candidates = []
    highs, lows = swing_points(candles)
    if direction == "BUY":
        for index, _ in highs:
            pivot = candles[index]
            low, high = round(min(pivot.open, pivot.close), 2), round(pivot.high, 2)
            confirmed_index = index + 2
            if suffix_max_close[confirmed_index + 1] <= high and low > 0:
                if low > 0:
                    candidates.append(Zone("SUPPLY", low, high, timeframe, pivot.time,
                                           confirmed_at=candles[confirmed_index].time))
        wanted_ob = "BEAR_OB"
    else:
        for index, _ in lows:
            pivot = candles[index]
            low, high = round(pivot.low, 2), round(max(pivot.open, pivot.close), 2)
            confirmed_index = index + 2
            if suffix_min_close[confirmed_index + 1] >= low:
                candidates.append(Zone("DEMAND", low, high, timeframe, pivot.time,
                                       confirmed_at=candles[confirmed_index].time))
        wanted_ob = "BULL_OB"

    search_back = 5
    impulse_atr = 1.2
    for i in range(search_back, count):
        current = candles[i]
        body = abs(current.close - current.open)
        prior = candles[i - search_back:i]
        if body < atr_value * impulse_atr:
            continue
        if (direction == "BUY" and current.close < current.open
                and current.close < min(c.low for c in prior)):
            kind = "BEAR_OB"
            origin = next((c for c in reversed(prior) if c.close > c.open), None)
        elif (direction == "SELL" and current.close > current.open
              and current.close > max(c.high for c in prior)):
            kind = "BULL_OB"
            origin = next((c for c in reversed(prior) if c.close < c.open), None)
        else:
            continue
        if kind != wanted_ob or origin is None:
            continue
        low, high = sorted((origin.open, origin.close))
        low, high = round(low, 2), round(high, 2)
        later_start = i + 1
        invalidated = (suffix_max_close[later_start] > high if kind == "BEAR_OB"
                       else suffix_min_close[later_start] < low)
        if not invalidated:
            candidates.append(Zone(kind, low, high, timeframe, origin.time,
                                   confirmed_at=current.time))

    if direction == "BUY":
        opposing = [z for z in candidates if z.low > entry]
        return min(opposing, key=lambda z: z.low) if opposing else None
    opposing = [z for z in candidates if z.high < entry]
    return max(opposing, key=lambda z: z.high) if opposing else None


def analyze_plan_a_setup(candles_by_timeframe: dict[str, list[Candle]],
                         now: datetime,
                         seen_signal_ids: Optional[list[str]] = None,
                         max_stop_points: float = 11.0,
                         _validation_token=None, _precomputed_ema=None) -> dict:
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
    if (_validation_token is not _REPLAY_VALIDATION_TOKEN
            and not all(_valid_candles(rows) for rows in (m5, m15, h1))):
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
    ema_values = _resolve_mtf_ema_values(m15, h1, _precomputed_ema, _validation_token)
    if ema_values is None:
        return {"status": "WAIT", "plan": "A", "reason": "Invalid precomputed EMA cache"}
    m15_ema, m15_prev, h1_ema, h1_prev = ema_values
    if None in (m5_atr, m15_atr, m15_ema, h1_ema, m15_prev, h1_prev):
        return {"status": "WAIT", "plan": "A", "reason": "ATR/EMA calculations are not ready"}
    bullish = m15[-1].close > m15_ema and h1[-1].close > h1_ema and m15_ema > m15_prev and h1_ema > h1_prev
    bearish = m15[-1].close < m15_ema and h1[-1].close < h1_ema and m15_ema < m15_prev and h1_ema < h1_prev
    if not bullish and not bearish:
        return {"status": "WAIT", "plan": "A",
                "reason": "M15/H1 trend and EMA20 slope are not aligned"}

    detected = detect_plan_a(m5, m5_atr, _validation_token=_validation_token)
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
    nearest = _nearest_plan_a_opposing_zone(m15, "M15", m15_atr, direction, entry)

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


def detect_plan_b(candles: list[Candle], atr_value: float,
                  retest_window: int = 20,
                  breakout_body_atr: float = 0.45,
                  retest_body_atr: float = 0.20,
                  _validation_token=None, _precomputed_swings=None) -> dict:
    """Detect a strong confirmed swing breakout followed by a held retest.

    Breakout levels are derived only from candles preceding the breakout.
    A candidate is returned only when the latest closed candle is the
    confirming retest, no later than retest_window candles after breakout.
    """
    if (_validation_token is not _REPLAY_VALIDATION_TOKEN and not _valid_candles(candles)):
        return {"status": "WAIT", "plan": "B", "reason": "Invalid or insufficient closed candles"}
    if (not isinstance(atr_value, (int, float)) or isinstance(atr_value, bool)
            or atr_value <= 0 or atr_value != atr_value or abs(atr_value) == float("inf")):
        return {"status": "WAIT", "plan": "B", "reason": "Invalid ATR value"}
    if (not isinstance(retest_window, int) or isinstance(retest_window, bool)
            or not 1 <= retest_window <= 20):
        return {"status": "WAIT", "plan": "B", "reason": "Retest window must be between 1 and 20 candles"}
    if (not isinstance(breakout_body_atr, (int, float)) or isinstance(breakout_body_atr, bool)
            or not isfinite(breakout_body_atr) or breakout_body_atr <= 0 or
            not isinstance(retest_body_atr, (int, float)) or isinstance(retest_body_atr, bool)
            or not isfinite(retest_body_atr) or retest_body_atr <= 0):
        return {"status": "WAIT", "plan": "B", "reason": "Invalid breakout/retest strength thresholds"}

    tolerance = max(float(atr_value) * 0.15, 0.01)
    latest_index = len(candles) - 1
    found = []
    # A retest on the latest candle can only originate within the configured
    # retest window. Earlier breakout indices cannot qualify, so skip them.
    # Confirmed swing points can be computed once: a swing at index k is
    # confirmed only when its two right-hand candles exist. For a breakout at
    # i, swing_points(candles[:i]) therefore contains exactly the full-series
    # swing points with index < i - 2. Binary-search that causal prefix to
    # preserve the original as-of rule without rescanning every prefix.
    from bisect import bisect_left, bisect_right
    if _precomputed_swings is None:
        cache = _build_plan_b_swing_cache(candles)
    else:
        if _validation_token is not _REPLAY_VALIDATION_TOKEN:
            return {"status": "WAIT", "plan": "B",
                    "reason": "Precomputed swing cache is restricted to validated replay"}
        if isinstance(_precomputed_swings, _PlanBSwingCache):
            cache = _precomputed_swings
        else:
            # Retain the legacy validated (highs, lows) tuple accepted by
            # direct tests/callers; the replay path uses the prebuilt index.
            try:
                all_swing_highs, all_swing_lows = _precomputed_swings
                if not isinstance(all_swing_highs, list) or not isinstance(all_swing_lows, list):
                    raise ValueError
                if any(not isinstance(item, tuple) or len(item) != 2
                       or not isinstance(item[0], int) or not isinstance(item[1], (int, float))
                       for item in all_swing_highs):
                    raise ValueError
                if any(not isinstance(item, tuple) or len(item) != 2
                       or not isinstance(item[0], int) or not isinstance(item[1], (int, float))
                       for item in all_swing_lows):
                    raise ValueError
                cache = _PlanBSwingCache((all_swing_highs, all_swing_lows))
            except (TypeError, ValueError):
                return {"status": "WAIT", "plan": "B", "reason": "Invalid precomputed swing cache"}
    highs_by_price = cache.highs_by_price
    lows_by_price = cache.lows_by_price
    first_possible_breakout = max(5, latest_index - retest_window)
    for i in range(first_possible_breakout, latest_index):
        breakout = candles[i]
        breakout_range = breakout.high - breakout.low
        if breakout_range <= 0:
            continue
        breakout_body = abs(breakout.close - breakout.open)
        breakout_location = (breakout.close - breakout.low) / breakout_range
        if breakout_body < float(atr_value) * float(breakout_body_atr):
            continue
        confirmed_before_breakout = i - 2
        prior_close = candles[i - 1].close
        # Report only swings inside the price band that could qualify. The
        # index cutoff remains strict, preserving the original causal rule.
        bull_lo = bisect_left(highs_by_price, (prior_close - tolerance, -1))
        bull_hi = bisect_left(highs_by_price, (breakout.close - tolerance, -1))
        bullish_levels = [
            price for price, swing_index in highs_by_price[bull_lo:bull_hi]
            if swing_index < confirmed_before_breakout
            and breakout.close > breakout.open and breakout_location >= 0.70
        ]
        bear_lo = bisect_right(lows_by_price, (breakout.close + tolerance, float("inf")))
        bear_hi = bisect_right(lows_by_price, (prior_close + tolerance, float("inf")))
        bearish_levels = [
            price for price, swing_index in lows_by_price[bear_lo:bear_hi]
            if swing_index < confirmed_before_breakout
            and breakout.close < breakout.open and breakout_location <= 0.30
        ]
        end = min(latest_index, i + retest_window)
        for j in range(i + 1, end + 1):
            retest = candles[j]
            retest_range = retest.high - retest.low
            if retest_range <= 0:
                continue
            retest_body = abs(retest.close - retest.open)
            retest_location = (retest.close - retest.low) / retest_range
            if retest_body < float(atr_value) * float(retest_body_atr):
                continue
            for level in bullish_levels:
                touched = retest.low <= level + tolerance and retest.high >= level - tolerance
                held = retest.close > level and retest.close > retest.open and retest_location >= 0.60
                if touched and held and j == latest_index:
                    found.append({
                        "direction": "BUY", "level": round(level, 2),
                        "breakout_index": i, "retest_index": j,
                        "breakout_time": breakout.time, "retest_time": retest.time,
                        "retest_extreme": retest.low,
                        "breakout_body": round(breakout_body, 3),
                        "retest_body": round(retest_body, 3),
                        "retest_close_location": round(retest_location, 3),
                    })
            for level in bearish_levels:
                touched = retest.high >= level - tolerance and retest.low <= level + tolerance
                held = retest.close < level and retest.close < retest.open and retest_location <= 0.40
                if touched and held and j == latest_index:
                    found.append({
                        "direction": "SELL", "level": round(level, 2),
                        "breakout_index": i, "retest_index": j,
                        "breakout_time": breakout.time, "retest_time": retest.time,
                        "retest_extreme": retest.high,
                        "breakout_body": round(breakout_body, 3),
                        "retest_body": round(retest_body, 3),
                        "retest_close_location": round(retest_location, 3),
                    })
    if not found:
        return {"status": "WAIT", "plan": "B",
                "reason": "No strong breakout with a confirmed retest/hold on the latest closed candle"}
    directions = {item["direction"] for item in found}
    if len(directions) != 1:
        return {"status": "NO_TRADE", "plan": "B",
                "reason": "Conflicting breakout/retest directions"}
    selected = max(found, key=lambda item: item["breakout_index"])
    return {
        "status": "CANDIDATE", "plan": "B",
        "direction": selected["direction"],
        "breakout_level": selected["level"],
        "level_source": "CONFIRMED_PRE_BREAKOUT_SWING",
        "breakout_candle": selected["breakout_time"],
        "retest_candle": selected["retest_time"],
        "retest_extreme": round(selected["retest_extreme"], 2),
        "breakout_body": selected["breakout_body"],
        "retest_body": selected["retest_body"],
        "retest_close_location": selected["retest_close_location"],
        "candles_to_retest": selected["retest_index"] - selected["breakout_index"],
        "max_retest_candles": retest_window,
        "note": "Closed-candle breakout/retest candidate only; MTF and global risk gates still required.",
    }


def analyze_plan_b_setup(candles_by_timeframe: dict[str, list[Candle]],
                         now: datetime,
                         seen_signal_ids: Optional[list[str]] = None,
                         max_stop_points: float = 11.0,
                         _validation_token=None, _precomputed_swings=None,
                         _precomputed_ema=None) -> dict:
    """Run Plan B through the same MTF, structural-stop, risk and lifecycle gates."""
    from friday2_core import atr, ema, detect_supply_demand_zones, detect_order_blocks, risk_gate, signal_lifecycle

    if not isinstance(now, datetime) or now.tzinfo is None:
        return {"status": "WAIT", "plan": "B", "reason": "Timezone-aware current time required"}
    if not isinstance(candles_by_timeframe, dict) or any(
            tf not in candles_by_timeframe or not isinstance(candles_by_timeframe[tf], list)
            for tf in ("M5", "M15", "H1")):
        return {"status": "WAIT", "plan": "B", "reason": "M5, M15 and H1 candles are required"}
    m5, m15, h1 = (candles_by_timeframe[tf] for tf in ("M5", "M15", "H1"))
    if any(len(rows) < 21 for rows in (m5, m15, h1)):
        return {"status": "WAIT", "plan": "B", "reason": "At least 21 closed candles per timeframe are required"}
    if (_validation_token is not _REPLAY_VALIDATION_TOKEN
            and not all(_valid_candles(rows) for rows in (m5, m15, h1))):
        return {"status": "WAIT", "plan": "B", "reason": "Timeframe candles failed chronology/OHLC validation"}
    try:
        if any(datetime.fromisoformat(rows[-1].time.replace("Z", "+00:00")) > now
               for rows in (m5, m15, h1)):
            return {"status": "WAIT", "plan": "B", "reason": "Future-dated timeframe candle rejected"}
    except (TypeError, ValueError):
        return {"status": "WAIT", "plan": "B", "reason": "Invalid timeframe candle timestamp"}
    if (not isinstance(max_stop_points, (int, float)) or isinstance(max_stop_points, bool)
            or max_stop_points <= 0 or max_stop_points != max_stop_points
            or abs(max_stop_points) == float("inf")):
        return {"status": "WAIT", "plan": "B", "reason": "Invalid maximum stop configuration"}

    m5_atr, m15_atr = atr(m5), atr(m15)
    ema_values = _resolve_mtf_ema_values(m15, h1, _precomputed_ema, _validation_token)
    if ema_values is None:
        return {"status": "WAIT", "plan": "B", "reason": "Invalid precomputed EMA cache"}
    m15_ema, m15_prev, h1_ema, h1_prev = ema_values
    if None in (m5_atr, m15_atr, m15_ema, h1_ema, m15_prev, h1_prev):
        return {"status": "WAIT", "plan": "B", "reason": "ATR/EMA calculations are not ready"}
    bullish = m15[-1].close > m15_ema and h1[-1].close > h1_ema and m15_ema > m15_prev and h1_ema > h1_prev
    bearish = m15[-1].close < m15_ema and h1[-1].close < h1_ema and m15_ema < m15_prev and h1_ema < h1_prev
    if not bullish and not bearish:
        return {"status": "WAIT", "plan": "B", "reason": "M15/H1 trend and EMA20 slope are not aligned"}

    detected = detect_plan_b(
        m5, m5_atr, _validation_token=_validation_token,
        _precomputed_swings=_precomputed_swings,
    )
    if detected.get("status") != "CANDIDATE":
        return detected
    direction = detected["direction"]
    if (direction == "BUY" and not bullish) or (direction == "SELL" and not bearish):
        return {"status": "WAIT", "plan": "B", "reason": "Plan B direction conflicts with M15/H1 bias",
                "detected_direction": direction,
                "bias": "BULLISH" if bullish else "BEARISH"}

    entry = m5[-1].close
    invalidation = detected["retest_extreme"]
    stop = round(invalidation - 0.01, 2) if direction == "BUY" else round(invalidation + 0.01, 2)
    risk = abs(entry - stop)
    if risk <= 0 or risk > max_stop_points:
        return {"status": "WAIT", "plan": "B", "reason": "Retest-anchored stop violates risk cap",
                "risk_points": round(risk, 3), "max_stop_points": max_stop_points}
    if risk < max(0.50, m5_atr * 0.35):
        return {"status": "WAIT", "plan": "B", "reason": "Retest-anchored stop is below volatility-aware minimum",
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
        return {"status": gate.status, "plan": "B", "reason": gate.reason,
                "direction": direction, "risk_gate": gate.to_dict()}
    signal = {
        "symbol": "XAUUSD", "timeframe": "M5", "direction": direction,
        "entry": gate.entry, "stop": gate.stop, "target1": gate.target1,
        "target2": gate.target2, "candle_time": m5[-1].time,
    }
    lifecycle = signal_lifecycle(signal, now, seen_signal_ids)
    if lifecycle["status"] != "VALID":
        return {"status": lifecycle["status"], "plan": "B",
                "reason": lifecycle["reason"], "signal": signal}
    return {
        **detected,
        "status": "CANDIDATE",
        "signal": signal,
        "signal_id": lifecycle["signal_id"],
        "bias": {"M15": "BULLISH" if bullish else "BEARISH",
                 "H1": "BULLISH" if bullish else "BEARISH"},
        "risk_gate": gate.to_dict(),
        "note": "Plan B passed MTF, breakout/retest stop, opposing-zone and lifecycle gates; alert candidate only.",
    }


def analyze_plan_c_setup(candles_by_timeframe: dict[str, list[Candle]],
                         now: datetime,
                         seen_signal_ids: Optional[list[str]] = None,
                         max_stop_points: float = 11.0,
                         _validation_token=None, _precomputed_ema=None) -> dict:
    """Run Plan C through MTF alignment, range-anchored stop and shared risk gates.

    The Asian midpoint remains TP1; if it cannot satisfy the common reward/risk
    and opposing-zone checks, the setup is rejected rather than moving the target.
    """
    from friday2_core import (
        atr, ema, detect_supply_demand_zones, detect_order_blocks,
        risk_gate, signal_lifecycle,
    )

    if not isinstance(now, datetime) or now.tzinfo is None:
        return {"status": "WAIT", "plan": "C", "reason": "Timezone-aware current time required"}
    if not isinstance(candles_by_timeframe, dict) or any(
            tf not in candles_by_timeframe or not isinstance(candles_by_timeframe[tf], list)
            for tf in ("M5", "M15", "H1")):
        return {"status": "WAIT", "plan": "C", "reason": "M5, M15 and H1 candles are required"}
    m5, m15, h1 = (candles_by_timeframe[tf] for tf in ("M5", "M15", "H1"))
    if any(len(rows) < 21 for rows in (m5, m15, h1)):
        return {"status": "WAIT", "plan": "C", "reason": "At least 21 closed candles per timeframe are required"}
    if (_validation_token is not _REPLAY_VALIDATION_TOKEN
            and not all(_valid_candles(rows) for rows in (m5, m15, h1))):
        return {"status": "WAIT", "plan": "C", "reason": "Timeframe candles failed chronology/OHLC validation"}
    try:
        if any(datetime.fromisoformat(rows[-1].time.replace("Z", "+00:00")) > now
               for rows in (m5, m15, h1)):
            return {"status": "WAIT", "plan": "C", "reason": "Future-dated timeframe candle rejected"}
    except (TypeError, ValueError):
        return {"status": "WAIT", "plan": "C", "reason": "Invalid timeframe candle timestamp"}
    if (not isinstance(max_stop_points, (int, float)) or isinstance(max_stop_points, bool)
            or max_stop_points <= 0 or max_stop_points != max_stop_points
            or abs(max_stop_points) == float("inf")):
        return {"status": "WAIT", "plan": "C", "reason": "Invalid maximum stop configuration"}

    detected = detect_plan_c(m5, expected_interval_minutes=5, _validation_token=_validation_token)
    if detected.get("status") != "CANDIDATE":
        return detected

    m5_atr, m15_atr = atr(m5), atr(m15)
    ema_values = _resolve_mtf_ema_values(m15, h1, _precomputed_ema, _validation_token)
    if ema_values is None:
        return {"status": "WAIT", "plan": "C", "reason": "Invalid precomputed EMA cache"}
    m15_ema, m15_prev, h1_ema, h1_prev = ema_values
    if None in (m5_atr, m15_atr, m15_ema, h1_ema, m15_prev, h1_prev):
        return {"status": "WAIT", "plan": "C", "reason": "ATR/EMA calculations are not ready"}
    bullish = (m15[-1].close > m15_ema and h1[-1].close > h1_ema
               and m15_ema > m15_prev and h1_ema > h1_prev)
    bearish = (m15[-1].close < m15_ema and h1[-1].close < h1_ema
               and m15_ema < m15_prev and h1_ema < h1_prev)
    direction = detected["direction"]
    if not ((direction == "BUY" and bullish) or (direction == "SELL" and bearish)):
        return {"status": "WAIT", "plan": "C",
                "reason": "Plan C rejection direction conflicts with M15/H1 EMA20 bias",
                "detected_direction": direction,
                "bias": "BULLISH" if bullish else "BEARISH" if bearish else "UNALIGNED"}

    entry = m5[-1].close
    invalidation = detected["invalidation"]
    stop = round(invalidation - 0.01, 2) if direction == "BUY" else round(invalidation + 0.01, 2)
    risk = abs(entry - stop)
    if risk <= 0 or risk > max_stop_points:
        return {"status": "WAIT", "plan": "C", "reason": "Range-rejection stop violates risk cap",
                "risk_points": round(risk, 3), "max_stop_points": max_stop_points}
    if risk < max(0.50, m5_atr * 0.35):
        return {"status": "WAIT", "plan": "C", "reason": "Range-rejection stop is below volatility-aware minimum",
                "risk_points": round(risk, 3)}

    target1 = detected["target1"]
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

    # Plan C's midpoint can be farther than the common 2R TP2. Keep TP2
    # beyond TP1 by at least 0.5R; the shared gate still caps the stop and
    # rejects any target that collides with a nearer opposing zone.
    target1_rr = abs(target1 - entry) / risk
    plan_c_target2_rr = max(2.0, target1_rr + 0.5)
    gate = risk_gate(direction, entry, stop, target1, m5_atr,
                     opposing_zone=nearest, max_stop_points=max_stop_points,
                     target2_rr=plan_c_target2_rr)
    if gate.status != "READY":
        return {"status": gate.status, "plan": "C", "reason": gate.reason,
                "direction": direction, "risk_gate": gate.to_dict()}
    signal = {
        "symbol": "XAUUSD", "timeframe": "M5", "direction": direction,
        "entry": gate.entry, "stop": gate.stop, "target1": gate.target1,
        "target2": gate.target2, "candle_time": m5[-1].time,
    }
    lifecycle = signal_lifecycle(signal, now, seen_signal_ids)
    if lifecycle["status"] != "VALID":
        return {"status": lifecycle["status"], "plan": "C",
                "reason": lifecycle["reason"], "signal": signal}
    return {
        **detected, "status": "CANDIDATE", "signal": signal,
        "signal_id": lifecycle["signal_id"],
        "bias": {"M15": "BULLISH" if bullish else "BEARISH",
                 "H1": "BULLISH" if bullish else "BEARISH"},
        "risk_gate": gate.to_dict(),
        "note": "Plan C passed complete Asian range, MTF, range-stop, midpoint target, opposing-zone and lifecycle gates; alert candidate only.",
    }
