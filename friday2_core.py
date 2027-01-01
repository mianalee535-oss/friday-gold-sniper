"""F.R.I.D.A.Y. 2.0 Phase-1 deterministic analysis core.

No broker execution, no messaging, no paid dependencies.
All prices are XAUUSD quote units. Only closed candles are accepted.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from hashlib import sha256
from datetime import datetime, timezone
from typing import Iterable, Optional


@dataclass(frozen=True)
class Candle:
    time: str
    open: float
    high: float
    low: float
    close: float


@dataclass
class Zone:
    kind: str
    low: float
    high: float
    timeframe: str
    formed_at: str
    touches: int = 0
    invalidated: bool = False
    confirmed_at: Optional[str] = None


@dataclass
class Decision:
    status: str
    direction: str
    reason: str
    score: int = 0
    entry: Optional[float] = None
    stop: Optional[float] = None
    target1: Optional[float] = None
    target2: Optional[float] = None
    risk_points: Optional[float] = None

    def to_dict(self):
        return asdict(self)


def parse_closed_candles(raw: list[dict], now: datetime, interval_minutes: int) -> list[Candle]:
    """Parse provider newest-first data, excluding the currently-forming candle.

    Provider timestamps must be ISO-like. A candle is closed only when its
    start time + interval <= now. Invalid rows are discarded; no synthetic data.
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if not isinstance(interval_minutes, int) or isinstance(interval_minutes, bool) or interval_minutes <= 0:
        raise ValueError("interval_minutes must be a positive integer")
    parsed = []
    for row in raw:
        try:
            stamp = datetime.fromisoformat(str(row["datetime"]).replace("Z", "+00:00"))
            # The scanner explicitly requests UTC from Twelve Data. A naive
            # timestamp is ambiguous and must not be silently treated as UTC.
            if stamp.tzinfo is None:
                continue
            raw_values = (row["open"], row["high"], row["low"], row["close"])
            # Reject JSON booleans before float conversion; bool is an int
            # subclass in Python and must never be treated as a market price.
            if any(isinstance(value, bool) for value in raw_values):
                continue
            candle = Candle(
                time=stamp.astimezone(timezone.utc).isoformat(),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
            )
            values = (candle.open, candle.high, candle.low, candle.close)
            if not all(v == v and abs(v) != float("inf") for v in values):
                continue
            # XAUUSD OHLC quotes must be strictly positive; reject corrupt
            # provider rows rather than allowing impossible prices downstream.
            if any(v <= 0 for v in values):
                continue
            if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close):
                continue
            if candle.low > candle.high:
                continue
            if stamp.timestamp() + interval_minutes * 60 <= now.timestamp():
                parsed.append(candle)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    parsed.sort(key=lambda c: c.time)
    # Remove duplicate timestamps deterministically.
    unique = {}
    conflicting = set()
    for candle in parsed:
        previous = unique.get(candle.time)
        if previous is None:
            unique[candle.time] = candle
        elif previous != candle:
            conflicting.add(candle.time)
    # Identical provider duplicates collapse to one row. Conflicting payloads
    # for the same instant are ambiguous and are excluded rather than silently
    # selecting whichever duplicate happened to arrive last.
    for stamp in conflicting:
        unique.pop(stamp, None)
    return list(unique.values())


def ema(values: list[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period:
        return None
    k = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    for price in values[period:]:
        value = price * k + value * (1.0 - k)
    return value


def ema_prefix_series(values: list[float], period: int) -> list[Optional[float]]:
    """Return the existing EMA definition for every chronological prefix.

    Each populated index is exactly ema(values[:index + 1], period), using
    the same initial SMA seed and recurrence. Intended for causal replay
    caches so repeated prefixes do not rescan all earlier values.
    """
    result: list[Optional[float]] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return result
    k = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    result[period - 1] = value
    for index in range(period, len(values)):
        value = values[index] * k + value * (1.0 - k)
        result[index] = value
    return result


def atr(candles: list[Candle], period: int = 14) -> Optional[float]:
    """Return the simple moving average of the last `period` True Ranges.

    This is an SMA-smoothed ATR variant, not Wilder/RMA ATR. Keep this
    distinction explicit because changing smoothing alters ATR-scaled rules.
    """
    if len(candles) < period + 1:
        return None
    # Only the final `period` true ranges contribute to the result.
    # Start at the first candle needed for that exact suffix, retaining its
    # preceding close; this preserves the same values and summation order
    # while avoiding a full-history scan on every replay decision.
    first_index = max(1, len(candles) - period)
    tr = []
    for i in range(first_index, len(candles)):
        cur, prev = candles[i], candles[i - 1]
        tr.append(max(cur.high - cur.low,
                      abs(cur.high - prev.close),
                      abs(cur.low - prev.close)))
    return sum(tr) / period


def swing_points(candles: list[Candle], left: int = 2, right: int = 2):
    highs, lows = [], []
    for i in range(left, len(candles) - right):
        window = candles[i-left:i+right+1]
        if all(candles[i].high >= x.high for j, x in enumerate(window) if j != left):
            if any(candles[i].high > x.high for j, x in enumerate(window) if j != left):
                highs.append((i, candles[i].high))
        if all(candles[i].low <= x.low for j, x in enumerate(window) if j != left):
            if any(candles[i].low < x.low for j, x in enumerate(window) if j != left):
                lows.append((i, candles[i].low))
    return highs, lows


def equal_levels(points: list[tuple[int, float]], tolerance: float):
    levels = []
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            if abs(points[i][1] - points[j][1]) <= tolerance:
                level = round((points[i][1] + points[j][1]) / 2, 2)
                if not any(abs(level - old) <= tolerance / 2 for old in levels):
                    levels.append(level)
    return levels


def detect_fvg(candles: list[Candle], timeframe: str) -> list[Zone]:
    zones = []
    for i in range(2, len(candles)):
        a, c = candles[i - 2], candles[i]
        if c.low > a.high:
            zones.append(Zone("BULL_FVG", a.high, c.low, timeframe, c.time))
        elif c.high < a.low:
            zones.append(Zone("BEAR_FVG", c.high, a.low, timeframe, c.time))
    return zones


def risk_gate(direction: str, entry: float, stop: float, target1: float,
              atr_value: float, opposing_zone: Optional[Zone] = None,
              max_stop_points: float = 11.0, target2_rr: float = 2.0) -> Decision:
    """Strict final risk gate. A stop wider than 11 points is rejected."""
    if direction not in ("BUY", "SELL"):
        return Decision("SKIP", "NO TRADE", "Invalid direction")
    values = (entry, stop, target1, atr_value, max_stop_points, target2_rr)
    if not all(
        isinstance(x, (int, float)) and not isinstance(x, bool)
        and x == x and abs(x) != float("inf")
        for x in values
    ):
        return Decision("SKIP", "NO TRADE", "Missing or invalid numeric input")
    if atr_value <= 0 or max_stop_points <= 0 or target2_rr <= 1.4:
        return Decision("SKIP", "NO TRADE", "Invalid volatility or risk configuration")
    if direction == "BUY":
        if not stop < entry < target1:
            return Decision("SKIP", "NO TRADE", "BUY levels are not correctly ordered")
        risk = entry - stop
        if opposing_zone and not opposing_zone.invalidated and entry < opposing_zone.low < target1:
            return Decision("WAIT", "NO TRADE", "Opposing supply/zone lies before TP1")
    else:
        if not target1 < entry < stop:
            return Decision("SKIP", "NO TRADE", "SELL levels are not correctly ordered")
        risk = stop - entry
        if opposing_zone and not opposing_zone.invalidated and target1 < opposing_zone.high < entry:
            return Decision("WAIT", "NO TRADE", "Opposing demand/zone lies before TP1")
    if risk > max_stop_points:
        return Decision("SKIP", "NO TRADE",
                        f"Stop distance {risk:.2f} exceeds hard cap {max_stop_points:.2f}",
                        risk_points=round(risk, 2))
    if risk < 0.01:
        return Decision("SKIP", "NO TRADE", "Stop distance is too small")
    rr = abs(target1 - entry) / risk
    if rr < 1.4:
        return Decision("SKIP", "NO TRADE", f"TP1 reward/risk {rr:.2f} is below 1.40",
                        risk_points=round(risk, 2))
    target2 = entry + risk * target2_rr if direction == "BUY" else entry - risk * target2_rr
    # Keep TP2 in front of a known opposing zone while preserving TP1.
    if opposing_zone and not opposing_zone.invalidated:
        if direction == "BUY" and target1 < opposing_zone.low < target2:
            target2 = opposing_zone.low - 0.01
        elif direction == "SELL" and target2 < opposing_zone.high < target1:
            target2 = opposing_zone.high + 0.01
    if (direction == "BUY" and target2 <= target1) or (direction == "SELL" and target2 >= target1):
        return Decision("WAIT", "NO TRADE", "No safe TP2 remains before opposing zone",
                        risk_points=round(risk, 2))
    return Decision("READY", direction, "Risk gate passed; setup confirmation still required",
                    score=0, entry=round(entry, 2), stop=round(stop, 2),
                    target1=round(target1, 2), target2=round(target2, 2),
                    risk_points=round(risk, 2))


def structure_snapshot(candles: list[Candle], timeframe: str,
                       atr_value: Optional[float], include_details: bool = True):
    """Return a structure summary; optionally skip expensive display-only detail.

    The setup engine needs only EMA/ATR and confirmed swings. Detailed zones,
    reactions, FVGs and event lists remain available to inspection callers.
    """
    if len(candles) < 20 or atr_value is None:
        return {"timeframe": timeframe, "ready": False, "reason": "Insufficient closed candles"}
    highs, lows = swing_points(candles)
    tolerance = max(atr_value * 0.15, 0.01)
    snapshot = {
        "timeframe": timeframe,
        "ready": True,
        "last_close": candles[-1].close,
        "ema20": ema([c.close for c in candles], 20),
        "atr14": round(atr_value, 3),
        "swing_highs": [round(p, 2) for _, p in highs[-8:]],
        "swing_lows": [round(p, 2) for _, p in lows[-8:]],
        "eqh": equal_levels(highs, tolerance),
        "eql": equal_levels(lows, tolerance),
    }
    if not include_details:
        return snapshot
    supply_demand = detect_supply_demand_zones(candles, timeframe, atr_value)
    order_blocks = detect_order_blocks(candles, timeframe, atr_value)
    snapshot.update({
        "fvg": [asdict(z) for z in detect_fvg(candles, timeframe)[-12:]],
        "supply_demand": [asdict(z) for z in supply_demand[-12:]],
        "zone_reactions": classify_zone_reactions(
            candles, (supply_demand + order_blocks)[-24:]
        ),
        "order_blocks": [asdict(z) for z in order_blocks[-12:]],
        "liquidity_sweeps": detect_liquidity_sweeps(candles, tolerance)[-12:],
        "breakout_retests": detect_breakout_retests(candles, tolerance)[-8:],
    })
    return snapshot



def detect_supply_demand_zones(candles: list[Candle], timeframe: str,
                               atr_value: float, left: int = 2, right: int = 2) -> list[Zone]:
    """Build deterministic zones from confirmed swing candles.

    Demand spans the pivot low to the candle body top; supply spans the body
    bottom to the pivot high. Later closes through the far edge invalidate it.
    """
    if atr_value <= 0:
        return []
    highs, lows = swing_points(candles, left, right)
    zones = []
    for index, price in lows:
        pivot = candles[index]
        zone = Zone("DEMAND", round(pivot.low, 2),
                    round(max(pivot.open, pivot.close), 2), timeframe, pivot.time,
                    confirmed_at=candles[index + right].time)
        for later in candles[index + right + 1:]:
            if later.close < zone.low:
                zone.invalidated = True
                break
            if later.low <= zone.high and later.high >= zone.low:
                zone.touches += 1
        zones.append(zone)
    for index, price in highs:
        pivot = candles[index]
        zone = Zone("SUPPLY", round(min(pivot.open, pivot.close), 2),
                    round(pivot.high, 2), timeframe, pivot.time,
                    confirmed_at=candles[index + right].time)
        for later in candles[index + right + 1:]:
            if later.close > zone.high:
                zone.invalidated = True
                break
            if later.high >= zone.low and later.low <= zone.high:
                zone.touches += 1
        zones.append(zone)
    return sorted(zones, key=lambda z: z.formed_at)



def classify_zone_reactions(candles: list[Candle], zones: list[Zone]) -> list[dict]:
    """Classify confirmed candle reactions to automatically detected zones.

    A demand/BULL_OB reaction requires a zone touch, bullish candle body, and
    close above the zone. A supply/BEAR_OB reaction requires the inverse.
    Touches without that close confirmation are not promoted to a reaction.
    """
    reactions = []
    for zone in zones:
        if zone.invalidated:
            reactions.append({
                "kind": zone.kind, "low": zone.low, "high": zone.high,
                "timeframe": zone.timeframe, "formed_at": zone.formed_at,
                "status": "INVALIDATED", "reaction_time": None,
            })
            continue
        known_at = zone.confirmed_at or zone.formed_at
        formed_index = next(
            (i for i, candle in enumerate(candles) if candle.time == known_at),
            None,
        )
        if formed_index is None:
            reactions.append({
                "kind": zone.kind, "low": zone.low, "high": zone.high,
                "timeframe": zone.timeframe, "formed_at": zone.formed_at,
                "status": "FORMATION_NOT_FOUND", "reaction_time": None,
            })
            continue
        later = candles[formed_index + 1:]
        touched = False
        confirmed = None
        for candle in later:
            overlaps = candle.low <= zone.high and candle.high >= zone.low
            if not overlaps:
                continue
            touched = True
            if (zone.kind in ("DEMAND", "BULL_OB")
                    and candle.close > zone.high and candle.close > candle.open):
                confirmed = ("BULLISH_REJECTION", candle.time)
                break
            if (zone.kind in ("SUPPLY", "BEAR_OB")
                    and candle.close < zone.low and candle.close < candle.open):
                confirmed = ("BEARISH_REJECTION", candle.time)
                break
        status, reaction_time = confirmed if confirmed else (
            ("TOUCHED_NO_CONFIRMATION", None) if touched else ("NOT_TESTED", None)
        )
        reactions.append({
            "kind": zone.kind, "low": zone.low, "high": zone.high,
            "timeframe": zone.timeframe, "formed_at": zone.formed_at,
            "status": status, "reaction_time": reaction_time,
        })
    return reactions


def detect_order_blocks(candles: list[Candle], timeframe: str,
                        atr_value: float, impulse_atr: float = 1.2,
                        search_back: int = 5) -> list[Zone]:
    """Find last opposite-colour candle before a structure-breaking impulse.

    This is a rule-based candidate detector, not discretionary ICT labelling.
    """
    if atr_value <= 0 or len(candles) < search_back + 2:
        return []
    zones = []
    for i in range(search_back, len(candles)):
        current = candles[i]
        body = abs(current.close - current.open)
        prior = candles[max(0, i - search_back):i]
        if body < atr_value * impulse_atr:
            continue
        if current.close > current.open and current.close > max(c.high for c in prior):
            candidates = [(j, c) for j, c in enumerate(prior, start=i-len(prior))
                          if c.close < c.open]
            kind = "BULL_OB"
        elif current.close < current.open and current.close < min(c.low for c in prior):
            candidates = [(j, c) for j, c in enumerate(prior, start=i-len(prior))
                          if c.close > c.open]
            kind = "BEAR_OB"
        else:
            continue
        if not candidates:
            continue
        j, origin = candidates[-1]
        low, high = sorted((origin.open, origin.close))
        zone = Zone(kind, round(low, 2), round(high, 2), timeframe, origin.time,
                    confirmed_at=current.time)
        for later in candles[i + 1:]:
            if (kind == "BULL_OB" and later.close < zone.low) or (
                    kind == "BEAR_OB" and later.close > zone.high):
                zone.invalidated = True
                break
            if later.low <= zone.high and later.high >= zone.low:
                zone.touches += 1
        zones.append(zone)
    return zones


def detect_liquidity_sweeps(candles: list[Candle], tolerance: float = 0.01,
                            left: int = 2, right: int = 2) -> list[dict]:
    """Detect wick-through-and-close-back events at confirmed swing liquidity."""
    highs, lows = swing_points(candles, left, right)
    sweeps = []
    for index, level in highs:
        for i in range(index + right + 1, len(candles)):
            c = candles[i]
            if c.high > level + tolerance and c.close < level:
                sweeps.append({"kind": "BUY_SIDE_SWEEP", "level": round(level, 2),
                               "time": c.time, "extreme": round(c.high, 2)})
                break
    for index, level in lows:
        for i in range(index + right + 1, len(candles)):
            c = candles[i]
            if c.low < level - tolerance and c.close > level:
                sweeps.append({"kind": "SELL_SIDE_SWEEP", "level": round(level, 2),
                               "time": c.time, "extreme": round(c.low, 2)})
                break
    return sorted(sweeps, key=lambda item: item["time"])


def detect_breakout_retests(candles: list[Candle], tolerance: float = 0.05,
                            left: int = 2, right: int = 2,
                            retest_window: int = 5) -> list[dict]:
    """Confirm close beyond a confirmed swing, followed by a retest/hold."""
    highs, lows = swing_points(candles, left, right)
    setups = []
    for index, level in highs:
        for i in range(index + right + 1, len(candles) - 1):
            if candles[i - 1].close <= level and candles[i].close > level + tolerance:
                end = min(len(candles), i + 1 + retest_window)
                for j in range(i + 1, end):
                    c = candles[j]
                    if c.low <= level + tolerance and c.high >= level - tolerance and c.close > level:
                        setups.append({"kind": "BULL_BREAK_RETEST", "level": round(level, 2),
                                       "breakout_time": candles[i].time, "retest_time": c.time})
                        break
                break
    for index, level in lows:
        for i in range(index + right + 1, len(candles) - 1):
            if candles[i - 1].close >= level and candles[i].close < level - tolerance:
                end = min(len(candles), i + 1 + retest_window)
                for j in range(i + 1, end):
                    c = candles[j]
                    if c.high >= level - tolerance and c.low <= level + tolerance and c.close < level:
                        setups.append({"kind": "BEAR_BREAK_RETEST", "level": round(level, 2),
                                       "breakout_time": candles[i].time, "retest_time": c.time})
                        break
                break
    return sorted(setups, key=lambda item: item["retest_time"])



def monitor_position(direction: str, entry: float, stop: float, target1: float,
                     target2: float, candles: list[Candle],
                     partial_taken: bool = False,
                     opposing_zones: Optional[list[Zone]] = None) -> dict:
    """Monitor every supplied closed candle in chronological order.

    Stop is evaluated before targets within the same candle because OHLC data
    cannot reveal intrabar order. TP1 alerts are emitted even when the latest
    candle has retraced, rather than checking only the final candle. This
    function remains alert-only and never executes or changes a trade.
    """
    if direction not in ("BUY", "SELL") or not isinstance(candles, list) or not candles:
        return {"status": "WAIT", "reason": "Invalid direction or no closed candles",
                "partial_profit": False, "reversal_risk": False}
    # Monitoring must fail closed on malformed, duplicate, or out-of-order
    # candle input; otherwise an earlier TP/stop event can be missed or replayed.
    previous_time = None
    previous_datetime = None
    for candle in candles:
        if not isinstance(candle, Candle) or not isinstance(candle.time, str) or not candle.time:
            return {"status": "WAIT", "reason": "Invalid candle data",
                    "partial_profit": False, "reversal_risk": False}
        candle_prices = (candle.open, candle.high, candle.low, candle.close)
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
                   and value == value and abs(value) != float("inf") and value > 0
                   for value in candle_prices):
            return {"status": "WAIT", "reason": "Invalid candle prices",
                    "partial_profit": False, "reversal_risk": False}
        if (candle.high < max(candle.open, candle.close, candle.low)
                or candle.low > min(candle.open, candle.close, candle.high)):
            return {"status": "WAIT", "reason": "Inconsistent candle OHLC",
                    "partial_profit": False, "reversal_risk": False}
        try:
            candle_datetime = datetime.fromisoformat(candle.time.replace("Z", "+00:00"))
        except ValueError:
            candle_datetime = None  # Unit-level callers may use opaque labels.
        if previous_time == candle.time:
            return {"status": "WAIT", "reason": "Candles must be unique and chronological",
                    "partial_profit": False, "reversal_risk": False}
        if candle_datetime is not None:
            if candle_datetime.tzinfo is None:
                return {"status": "WAIT", "reason": "Candle timestamps must include a timezone",
                        "partial_profit": False, "reversal_risk": False}
            if previous_datetime is not None and candle_datetime <= previous_datetime:
                return {"status": "WAIT", "reason": "Candles must be unique and chronological",
                        "partial_profit": False, "reversal_risk": False}
        previous_time = candle.time
        previous_datetime = candle_datetime
    nums = (entry, stop, target1, target2)
    if not all(
        isinstance(x, (int, float)) and not isinstance(x, bool)
        and x == x and abs(x) != float("inf") and x > 0
        for x in nums
    ):
        return {"status": "WAIT", "reason": "Invalid position levels",
                "partial_profit": False, "reversal_risk": False}
    if not isinstance(partial_taken, bool):
        return {"status": "WAIT", "reason": "partial_taken must be boolean",
                "partial_profit": False, "reversal_risk": False}
    if opposing_zones is not None and (
        not isinstance(opposing_zones, list)
        or any(not isinstance(zone, Zone) for zone in opposing_zones)
    ):
        return {"status": "WAIT", "reason": "Invalid opposing-zone data",
                "partial_profit": False, "reversal_risk": False}
    if direction == "BUY" and not stop < entry < target1 < target2:
        return {"status": "WAIT", "reason": "BUY levels are not ordered",
                "partial_profit": False, "reversal_risk": False}
    if direction == "SELL" and not target2 < target1 < entry < stop:
        return {"status": "WAIT", "reason": "SELL levels are not ordered",
                "partial_profit": False, "reversal_risk": False}

    stopped = False
    tp1_hit = False
    tp2_hit = False
    partial_alert = False
    exit_candle = None
    tp1_event_candle = None
    for candle in candles:
        if direction == "BUY":
            candle_stop = candle.low <= stop
            candle_tp1 = candle.high >= target1
            candle_tp2 = candle.high >= target2
        else:
            candle_stop = candle.high >= stop
            candle_tp1 = candle.low <= target1
            candle_tp2 = candle.low <= target2

        # Conservative rule: if stop and target overlap in one candle,
        # assume stop happened first and do not credit that candle's target.
        if candle_stop:
            stopped = True
            exit_candle = candle
            break
        if candle_tp2:
            tp1_hit = True
            tp2_hit = True
            partial_alert = partial_alert or not partial_taken
            exit_candle = candle
            break
        if candle_tp1:
            tp1_hit = True
            if not partial_taken:
                # Record TP1 once, then keep scanning later closed candles.
                # Breaking here would hide a later stop or TP2 event.
                partial_alert = True
                partial_taken = True
                tp1_event_candle = candle
                if exit_candle is None:
                    exit_candle = candle

    last = candles[-1]
    zones = [z for z in (opposing_zones or []) if not z.invalidated]
    zone_close = any(
        (direction == "BUY" and z.kind in ("SUPPLY", "BEAR_OB")
             and last.high >= z.low and last.close < z.low)
        or (direction == "SELL" and z.kind in ("DEMAND", "BULL_OB")
             and last.low <= z.high and last.close > z.high)
        for z in zones
    )
    sweep_kind = "BUY_SIDE_SWEEP" if direction == "BUY" else "SELL_SIDE_SWEEP"
    sweeps = detect_liquidity_sweeps(candles)
    sweep_against = any(s["kind"] == sweep_kind and s["time"] == last.time for s in sweeps)
    reversal = zone_close or sweep_against

    if stopped:
        status = "STOP_TOUCHED"
    elif tp2_hit:
        status = "TP2_TOUCHED"
    elif partial_alert:
        status = "TP1_PARTIAL_ALERT"
    elif reversal:
        status = "REVERSAL_WARNING"
    else:
        status = "MONITOR"
    return {
        "status": status,
        "last_closed_candle": last.time,
        "event_candle": exit_candle.time if exit_candle else None,
        "tp1_event_candle": tp1_event_candle.time if tp1_event_candle else None,
        "partial_profit": bool(partial_alert),
        "reversal_risk": bool(reversal),
        "reversal_reasons": (["opposing_zone_close"] if zone_close else []) +
                            (["liquidity_sweep"] if sweep_against else []),
        "stop_touched": bool(stopped),
        "tp1_touched": bool(tp1_hit),
        "tp2_touched": bool(tp2_hit),
        "note": "Alert only; no broker execution and no automatic level changes.",
    }


def signal_lifecycle(signal: dict, now: datetime, seen_signal_ids: Optional[list[str]] = None,
                     max_age_minutes: int = 15) -> dict:
    """Validate, identify and de-duplicate a proposed signal without execution."""
    required = ("symbol", "timeframe", "direction", "entry", "stop", "target1", "candle_time")
    missing = [key for key in required if key not in signal]
    if missing:
        return {"status": "REJECTED", "reason": "Missing fields: " + ", ".join(missing)}
    if now.tzinfo is None:
        return {"status": "REJECTED", "reason": "now must be timezone-aware"}
    if signal["symbol"] != "XAUUSD":
        return {"status": "REJECTED", "reason": "Only XAUUSD is enabled"}
    if signal["direction"] not in ("BUY", "SELL"):
        return {"status": "REJECTED", "reason": "Invalid direction"}
    try:
        candle_time = datetime.fromisoformat(str(signal["candle_time"]).replace("Z", "+00:00"))
        if candle_time.tzinfo is None:
            return {"status": "REJECTED",
                    "reason": "Signal candle timestamp must include a timezone"}
        age = (now - candle_time).total_seconds() / 60
        raw_levels = [signal[k] for k in ("entry", "stop", "target1")]
        if not all(
            isinstance(value, (int, float)) and not isinstance(value, bool)
            for value in raw_levels
        ):
            raise ValueError("price levels must be numeric")
        numeric = [float(value) for value in raw_levels]
        if not all(v == v and abs(v) != float("inf") and v > 0 for v in numeric):
            raise ValueError("price levels must be finite and positive")
    except (TypeError, ValueError, OverflowError):
        return {"status": "REJECTED", "reason": "Invalid candle time or price levels"}
    if age < 0:
        return {"status": "REJECTED", "reason": "Signal candle is in the future"}
    if age > max_age_minutes:
        return {"status": "EXPIRED", "reason": "Signal is too old", "age_minutes": round(age, 2)}
    entry, stop, target = numeric
    if signal["direction"] == "BUY" and not stop < entry < target:
        return {"status": "REJECTED", "reason": "BUY levels are not ordered"}
    if signal["direction"] == "SELL" and not target < entry < stop:
        return {"status": "REJECTED", "reason": "SELL levels are not ordered"}
    identity = "|".join(str(signal[k]) for k in
                        ("symbol", "timeframe", "direction", "entry", "stop", "target1", "candle_time"))
    signal_id = sha256(identity.encode("utf-8")).hexdigest()[:16]
    if signal_id in (seen_signal_ids or []):
        return {"status": "DUPLICATE", "signal_id": signal_id,
                "reason": "This exact signal has already been processed"}
    return {"status": "VALID", "signal_id": signal_id,
            "age_minutes": round(age, 2),
            "reason": "Valid new signal; risk gate and setup confirmation still required"}



def analyze_xauusd_setup(candles_by_timeframe: dict[str, list[Candle]],
                         now: datetime,
                         seen_signal_ids: Optional[list[str]] = None,
                         max_stop_points: float = 11.0) -> dict:
    """Create a rule-based XAUUSD setup candidate from closed M5/M15/H1 candles.

    H1 and M15 EMA20 must agree; M5 must confirm with a fresh liquidity sweep
    or breakout/retest. This produces an alert candidate only, never an order.
    """
    if now.tzinfo is None:
        return {"status": "WAIT", "reason": "Timezone-aware current time required"}
    required_tfs = ("M5", "M15", "H1")
    if any(tf not in candles_by_timeframe for tf in required_tfs):
        return {"status": "WAIT", "reason": "M5, M15 and H1 candles are all required"}
    snapshots = {}
    for tf in required_tfs:
        candles = candles_by_timeframe[tf]
        if len(candles) < 21:
            return {"status": "WAIT", "reason": f"Insufficient closed {tf} candles"}
        volatility = atr(candles)
        snap = structure_snapshot(candles, tf, volatility, include_details=False)
        if not snap["ready"]:
            return {"status": "WAIT", "reason": f"{tf} structure is not ready"}
        snapshots[tf] = snap

    m5, m15, h1 = (candles_by_timeframe[tf] for tf in required_tfs)
    m15_atr = atr(m15)
    # Price location alone can label a flat or rolling-over EMA as a trend.
    # Require both higher-timeframe EMA20 slopes to agree as well.
    m15_prev_ema = ema([c.close for c in m15[:-1]], 20)
    h1_prev_ema = ema([c.close for c in h1[:-1]], 20)
    m15_up = snapshots["M15"]["ema20"] > m15_prev_ema
    h1_up = snapshots["H1"]["ema20"] > h1_prev_ema
    m15_down = snapshots["M15"]["ema20"] < m15_prev_ema
    h1_down = snapshots["H1"]["ema20"] < h1_prev_ema
    bullish_bias = (m15[-1].close > snapshots["M15"]["ema20"]
                    and h1[-1].close > snapshots["H1"]["ema20"] and m15_up and h1_up)
    bearish_bias = (m15[-1].close < snapshots["M15"]["ema20"]
                    and h1[-1].close < snapshots["H1"]["ema20"] and m15_down and h1_down)
    if not bullish_bias and not bearish_bias:
        return {"status": "WAIT",
                "reason": "M15 and H1 price/EMA20 slope alignment is not confirmed"}

    last = m5[-1]
    m5_atr = snapshots["M5"]["atr14"]
    tolerance = max(m5_atr * 0.15, 0.01)
    sweeps = detect_liquidity_sweeps(m5, tolerance)
    retests = detect_breakout_retests(m5, tolerance)
    if bullish_bias:
        triggers = [x for x in sweeps if x["kind"] == "SELL_SIDE_SWEEP" and x["time"] == last.time]
        triggers += [x for x in retests if x["kind"] == "BULL_BREAK_RETEST" and x["retest_time"] == last.time]
        direction = "BUY"
        swing_candidates = [price for _, price in swing_points(m5)[1] if price < last.close]
        opposing = [z for z in detect_supply_demand_zones(m15, "M15", m15_atr)
                    if z.kind == "SUPPLY" and not z.invalidated and z.low > last.close]
        opposing += [z for z in detect_order_blocks(m15, "M15", m15_atr)
                     if z.kind == "BEAR_OB" and not z.invalidated and z.low > last.close]
    else:
        triggers = [x for x in sweeps if x["kind"] == "BUY_SIDE_SWEEP" and x["time"] == last.time]
        triggers += [x for x in retests if x["kind"] == "BEAR_BREAK_RETEST" and x["retest_time"] == last.time]
        direction = "SELL"
        swing_candidates = [price for _, price in swing_points(m5)[0] if price > last.close]
        opposing = [z for z in detect_supply_demand_zones(m15, "M15", m15_atr)
                    if z.kind == "DEMAND" and not z.invalidated and z.high < last.close]
        opposing += [z for z in detect_order_blocks(m15, "M15", m15_atr)
                     if z.kind == "BULL_OB" and not z.invalidated and z.high < last.close]
    if not triggers:
        return {"status": "WAIT", "reason": "No fresh M5 liquidity sweep or breakout/retest confirmation"}

    # A wick through liquidity is not enough: the closed trigger candle must
    # reject in the trade direction and finish near the directional edge.
    candle_range = last.high - last.low
    if candle_range <= 0:
        return {"status": "WAIT", "reason": "Trigger candle has no valid range"}
    close_location = (last.close - last.low) / candle_range
    if direction == "BUY" and (last.close <= last.open or close_location < 0.65):
        return {"status": "WAIT", "reason": "Bullish trigger candle lacks strong close confirmation"}
    if direction == "SELL" and (last.close >= last.open or close_location > 0.35):
        return {"status": "WAIT", "reason": "Bearish trigger candle lacks strong close confirmation"}

    # Require actual directional displacement as well as a close near the
    # candle edge. This filters weak, thin-body candles that can otherwise
    # qualify solely because of a long wick. The threshold is ATR-normalized.
    trigger_body = abs(last.close - last.open)
    minimum_displacement = m5_atr * 0.35
    if trigger_body < minimum_displacement:
        return {
            "status": "WAIT",
            "reason": (
                f"Trigger displacement {trigger_body:.2f} is below "
                f"ATR threshold {minimum_displacement:.2f}"
            ),
        }

    # Anchor the stop to the actual trigger's invalidation point. A sweep
    # is invalidated beyond its wick extreme; a breakout/retest is invalidated
    # beyond the retest candle. Do not substitute an unrelated old swing.
    trigger = max(
        triggers,
        key=lambda item: item.get("time") or item.get("retest_time") or "",
    )
    if trigger.get("kind") in ("SELL_SIDE_SWEEP", "BUY_SIDE_SWEEP"):
        invalidation = trigger.get("extreme")
    elif trigger.get("kind") in ("BULL_BREAK_RETEST", "BEAR_BREAK_RETEST"):
        invalidation = last.low if direction == "BUY" else last.high
    else:
        invalidation = None
    if (not isinstance(invalidation, (int, float)) or invalidation <= 0
            or (direction == "BUY" and invalidation >= last.close)
            or (direction == "SELL" and invalidation <= last.close)):
        return {"status": "WAIT", "reason": "Trigger invalidation level is not valid"}

    stop = round(invalidation - 0.01, 2) if direction == "BUY" else round(invalidation + 0.01, 2)
    risk = abs(last.close - stop)
    if risk <= 0 or risk > max_stop_points:
        return {"status": "WAIT", "reason": "Calculated stop violates risk limits"}
    # Reject structurally meaningless micro-stops. The ATR floor adapts to
    # volatility while the absolute floor prevents near-zero risk distances.
    minimum_risk = max(0.50, m5_atr * 0.35)
    if risk < minimum_risk:
        return {"status": "WAIT", "reason":
                f"Stop distance {risk:.2f} is below volatility-aware minimum {minimum_risk:.2f}"}
    target1 = round(last.close + risk * 1.5, 2) if direction == "BUY" else round(last.close - risk * 1.5, 2)
    nearest_zone = None
    if opposing:
        nearest_zone = min(opposing, key=lambda z: z.low - last.close) if direction == "BUY" else max(
            opposing, key=lambda z: z.high - last.close)
    gate = risk_gate(direction, last.close, stop, target1, m5_atr,
                     opposing_zone=nearest_zone, max_stop_points=max_stop_points)
    if gate.status != "READY":
        return {"status": gate.status, "reason": gate.reason, "direction": direction}
    signal = {
        "symbol": "XAUUSD", "timeframe": "M5", "direction": direction,
        "entry": gate.entry, "stop": gate.stop, "target1": gate.target1,
        "target2": gate.target2, "candle_time": last.time,
    }
    lifecycle = signal_lifecycle(signal, now, seen_signal_ids)
    if lifecycle["status"] != "VALID":
        return {"status": lifecycle["status"], "reason": lifecycle["reason"],
                "signal": signal}
    return {
        "status": "CANDIDATE",
        "direction": direction,
        "signal": signal,
        "signal_id": lifecycle["signal_id"],
        "trigger": trigger,
        "bias": {"M15": "BULLISH" if bullish_bias else "BEARISH",
                 "H1": "BULLISH" if bullish_bias else "BEARISH"},
        "risk_gate": gate.to_dict(),
        "note": "Closed-candle setup candidate only; no order execution.",
    }



def analyze_twelvedata_payloads(raw_by_timeframe: dict[str, list[dict]],
                                now: datetime,
                                seen_signal_ids: Optional[list[str]] = None,
                                max_stop_points: float = 11.0) -> dict:
    """Adapter for Twelve Data time_series values; only completed candles pass."""
    intervals = {"M5": 5, "M15": 15, "H1": 60}
    for timeframe in intervals:
        if not isinstance(raw_by_timeframe.get(timeframe), list):
            return {"status": "WAIT", "reason": f"Missing Twelve Data {timeframe} values"}
    candles_by_timeframe = {}
    for timeframe, minutes in intervals.items():
        raw = raw_by_timeframe[timeframe]
        candles = parse_closed_candles(raw, now, minutes)
        if len(candles) < 21:
            return {"status": "WAIT",
                    "reason": f"Only {len(candles)} closed {timeframe} candles; 21 required"}
        candles_by_timeframe[timeframe] = candles
    return analyze_xauusd_setup(candles_by_timeframe, now, seen_signal_ids,
                                 max_stop_points)



def evaluate_trade_path(direction: str, entry: float, stop: float,
                        target1: float, target2: float,
                        future_candles: list[Candle],
                        partial_fraction: float = 0.5) -> dict:
    """Conservative OHLC path evaluator for offline backtests only.

    If stop and a profit target are both inside the same candle range, stop is
    assumed first. TP1 realizes partial_fraction; the remainder exits at TP2
    or stop. The supplied candles must begin after the signal candle.
    """
    levels = (entry, stop, target1, target2, partial_fraction)
    if direction not in ("BUY", "SELL") or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool)
            and v == v and abs(v) != float("inf")
            for v in levels):
        return {"status": "INVALID", "reason": "Invalid direction or numeric levels"}
    if not 0 < partial_fraction < 1:
        return {"status": "INVALID", "reason": "partial_fraction must be between 0 and 1"}
    if direction == "BUY" and not stop < entry < target1 < target2:
        return {"status": "INVALID", "reason": "BUY levels are not ordered"}
    if direction == "SELL" and not target2 < target1 < entry < stop:
        return {"status": "INVALID", "reason": "SELL levels are not ordered"}
    if not isinstance(future_candles, list):
        return {"status": "INVALID", "reason": "future_candles must be a list"}
    seen_times = set()
    previous_datetime = None
    for candle in future_candles:
        if (not isinstance(candle, Candle) or not isinstance(candle.time, str)
                or not candle.time or candle.time in seen_times):
            return {"status": "INVALID", "reason": "Invalid or duplicate future candle"}
        seen_times.add(candle.time)
        try:
            candle_datetime = datetime.fromisoformat(candle.time.replace("Z", "+00:00"))
        except ValueError:
            candle_datetime = None  # Opaque labels are retained for unit-level callers.
        if candle_datetime is not None:
            if candle_datetime.tzinfo is None or (
                previous_datetime is not None and candle_datetime <= previous_datetime
            ):
                return {"status": "INVALID", "reason": "Future candles must be timezone-aware and chronological"}
        previous_datetime = candle_datetime
        prices = (candle.open, candle.high, candle.low, candle.close)
        if not all(
            isinstance(value, (int, float)) and not isinstance(value, bool)
            and value == value and abs(value) != float("inf") and value > 0
            for value in prices
        ):
            return {"status": "INVALID", "reason": "Invalid future candle prices"}
        if (candle.high < max(candle.open, candle.close, candle.low)
                or candle.low > min(candle.open, candle.close, candle.high)):
            return {"status": "INVALID", "reason": "Inconsistent future candle OHLC"}
    risk = abs(entry - stop)
    t1_r = abs(target1 - entry) / risk
    t2_r = abs(target2 - entry) / risk
    remaining = 1.0
    realized_r = 0.0
    tp1_taken = False
    for candle in future_candles:
        if direction == "BUY":
            stop_hit = candle.low <= stop
            tp1_hit = candle.high >= target1
            tp2_hit = candle.high >= target2
        else:
            stop_hit = candle.high >= stop
            tp1_hit = candle.low <= target1
            tp2_hit = candle.low <= target2
        if stop_hit:
            realized_r -= remaining
            return {
                "status": "TP1_THEN_STOP" if tp1_taken else "STOP",
                "realized_r": round(realized_r, 4),
                "tp1_taken": tp1_taken,
                "remaining_fraction": 0.0,
                "exit_time": candle.time,
                "assumption": "Stop-first when stop and target overlap in one candle.",
            }
        if tp2_hit:
            if not tp1_taken:
                realized_r += partial_fraction * t1_r
                remaining -= partial_fraction
                tp1_taken = True
            realized_r += remaining * t2_r
            return {
                "status": "TP2",
                "realized_r": round(realized_r, 4),
                "tp1_taken": tp1_taken,
                "remaining_fraction": 0.0,
                "exit_time": candle.time,
                "assumption": "Stop-first when stop and target overlap in one candle.",
            }
        if tp1_hit and not tp1_taken:
            realized_r += partial_fraction * t1_r
            remaining -= partial_fraction
            tp1_taken = True
    return {
        "status": "OPEN",
        "realized_r": round(realized_r, 4),
        "tp1_taken": tp1_taken,
        "remaining_fraction": round(remaining, 4),
        "exit_time": None,
        "assumption": "No forced exit; path ended before stop or TP2.",
    }



def summarize_backtest_results(results: list[dict]) -> dict:
    """Summarize closed, realized-R outcomes; OPEN/INVALID rows are excluded."""
    closed_statuses = {"STOP", "TP1_THEN_STOP", "TP2"}
    realized = []
    for item in results:
        if not isinstance(item, dict) or item.get("status") not in closed_statuses:
            continue
        value = item.get("realized_r")
        if isinstance(value, (int, float)) and value == value and abs(value) != float("inf"):
            realized.append(float(value))
    if not realized:
        return {"status": "NO_CLOSED_TRADES", "closed_trades": 0,
                "win_rate_pct": None, "expectancy_r": None, "max_drawdown_r": None}
    wins = sum(1 for value in realized if value > 0)
    equity = peak = drawdown = 0.0
    for value in realized:
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    return {
        "status": "READY",
        "closed_trades": len(realized),
        "wins": wins,
        "losses": sum(1 for value in realized if value < 0),
        "breakeven": sum(1 for value in realized if value == 0),
        "win_rate_pct": round(wins / len(realized) * 100, 2),
        "expectancy_r": round(sum(realized) / len(realized), 4),
        "max_drawdown_r": round(drawdown, 4),
        "total_r": round(sum(realized), 4),
    }
