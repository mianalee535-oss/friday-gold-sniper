"""F.R.I.D.A.Y. 2.0 Phase-1 deterministic analysis core.

No broker execution, no messaging, no paid dependencies.
All prices are XAUUSD quote units. Only closed candles are accepted.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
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
    parsed = []
    for row in raw:
        try:
            stamp = datetime.fromisoformat(str(row["datetime"]).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            candle = Candle(
                time=stamp.isoformat(),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
            )
            values = (candle.open, candle.high, candle.low, candle.close)
            if not all(v == v and abs(v) != float("inf") for v in values):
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
    for candle in parsed:
        unique[candle.time] = candle
    return list(unique.values())


def ema(values: list[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period:
        return None
    k = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    for price in values[period:]:
        value = price * k + value * (1.0 - k)
    return value


def atr(candles: list[Candle], period: int = 14) -> Optional[float]:
    if len(candles) < period + 1:
        return None
    tr = []
    for i in range(1, len(candles)):
        cur, prev = candles[i], candles[i - 1]
        tr.append(max(cur.high - cur.low,
                      abs(cur.high - prev.close),
                      abs(cur.low - prev.close)))
    return sum(tr[-period:]) / period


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
              max_stop_points: float = 11.0) -> Decision:
    """Strict final risk gate. A stop wider than 11 points is rejected."""
    if direction not in ("BUY", "SELL"):
        return Decision("SKIP", "NO TRADE", "Invalid direction")
    values = (entry, stop, target1, atr_value, max_stop_points)
    if not all(isinstance(x, (int, float)) and x == x and abs(x) != float("inf") for x in values):
        return Decision("SKIP", "NO TRADE", "Missing or invalid numeric input")
    if atr_value <= 0 or max_stop_points <= 0:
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
    return Decision("READY", direction, "Risk gate passed; setup confirmation still required",
                    score=0, entry=round(entry, 2), stop=round(stop, 2),
                    target1=round(target1, 2), risk_points=round(risk, 2))


def structure_snapshot(candles: list[Candle], timeframe: str, atr_value: Optional[float]):
    if len(candles) < 20 or atr_value is None:
        return {"timeframe": timeframe, "ready": False, "reason": "Insufficient closed candles"}
    highs, lows = swing_points(candles)
    tolerance = max(atr_value * 0.15, 0.01)
    return {
        "timeframe": timeframe,
        "ready": True,
        "last_close": candles[-1].close,
        "ema20": ema([c.close for c in candles], 20),
        "atr14": round(atr_value, 3),
        "swing_highs": [round(p, 2) for _, p in highs[-8:]],
        "swing_lows": [round(p, 2) for _, p in lows[-8:]],
        "eqh": equal_levels(highs, tolerance),
        "eql": equal_levels(lows, tolerance),
        "fvg": [asdict(z) for z in detect_fvg(candles, timeframe)[-12:]],
    }
