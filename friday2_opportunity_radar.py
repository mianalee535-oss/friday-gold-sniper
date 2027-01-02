"""F.R.I.D.A.Y. 2.0 Opportunity Radar: five-engine research architecture.

Engine 1 maps liquidity; Engine 2 evaluates sweep/flip in both directions;
Engine 3 keeps aggressive and confirmed entries separate; Engine 4 applies
location, 11-point stop and attested $15 sizing gates; Engine 5 audits every
candidate, fill and missed move. Research-only: no broker or alert side effects.
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo

from friday2_core import (Candle, atr, equal_levels, swing_points,
                          detect_supply_demand_zones)

MUSCAT = ZoneInfo("Asia/Muscat")
ASIAN_START_HOUR = 0
ASIAN_END_HOUR = 8
BODY_ATR = 0.35
LEVEL_TOLERANCE_ATR = 0.15
STOP_BUFFER = 0.01
MAX_STOP_POINTS = 11.0
MAX_RISK_USD = 15.0


def _dt(value):
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware candle timestamps required")
    return stamp.astimezone(MUSCAT)


def _valid(rows, minimum=3):
    if not isinstance(rows, list) or len(rows) < minimum:
        return False
    previous = None
    for c in rows:
        if not isinstance(c, Candle):
            return False
        vals = (c.open, c.high, c.low, c.close)
        if any(not isinstance(v, (int, float)) or isinstance(v, bool)
               or v != v or abs(v) == float("inf") or v <= 0 for v in vals):
            return False
        if c.low > min(c.open, c.close) or c.high < max(c.open, c.close) or c.low > c.high:
            return False
        try:
            stamp = _dt(c.time)
        except (TypeError, ValueError):
            return False
        if previous is not None and stamp <= previous:
            return False
        previous = stamp
    return True


def _level(kind, price, source, formed_at, timeframe):
    return {"level_id": hashlib.sha256(
        f"{kind}|{price:.3f}|{source}|{formed_at}".encode()).hexdigest()[:16],
        "kind": kind, "price": round(float(price), 2), "source": source,
        "formed_at": formed_at, "timeframe": timeframe}


def liquidity_map(candles_by_tf):
    """Engine 1. Map only levels observable from supplied closed candles.

    Asian window is a provisional 00:00-08:00 Asia/Muscat research convention.
    Previous-day/session completeness is reported as unverified, never assumed.
    """
    m5 = candles_by_tf.get("M5", []) if isinstance(candles_by_tf, dict) else []
    m15 = candles_by_tf.get("M15", []) if isinstance(candles_by_tf, dict) else []
    if not _valid(m5, 20) or not _valid(m15, 20):
        return {"status": "UNAVAILABLE", "levels": [],
                "reason": "Need at least 20 valid closed M5 and M15 candles"}
    latest = _dt(m5[-1].time)
    # Use the most recent earlier trading date actually present in the
    # observable history; weekends/holidays must not force a calendar-day gap.
    prior_dates = sorted({_dt(c.time).date() for c in m5
                          if _dt(c.time).date() < latest.date()})
    prior_day = prior_dates[-1] if prior_dates else None
    prior = [c for c in m5 if prior_day is not None
             and _dt(c.time).date() == prior_day]
    # A session level is eligible only after the full provisional window has
    # closed and every expected 5-minute timestamp is present. Partial data
    # must never masquerade as a completed Asian range.
    asian_expected = [
        datetime.combine(latest.date(), datetime.min.time(), MUSCAT)
        + __import__("datetime").timedelta(minutes=5 * i)
        for i in range(ASIAN_END_HOUR * 12)
    ]
    asian_by_time = {_dt(c.time): c for c in m5
                     if _dt(c.time).date() == latest.date()
                     and ASIAN_START_HOUR <= _dt(c.time).hour < ASIAN_END_HOUR}
    asian_complete = (latest.hour >= ASIAN_END_HOUR
                      and all(stamp in asian_by_time for stamp in asian_expected))
    asian = [asian_by_time[stamp] for stamp in asian_expected] if asian_complete else []
    levels = []
    if prior:
        levels += [_level("BUY_SIDE", max(c.high for c in prior), "PDH", prior[-1].time, "M5"),
                   _level("SELL_SIDE", min(c.low for c in prior), "PDL", prior[-1].time, "M5")]
    if asian:
        levels += [_level("BUY_SIDE", max(c.high for c in asian), "ASIAN_HIGH", asian[-1].time, "M5"),
                   _level("SELL_SIDE", min(c.low for c in asian), "ASIAN_LOW", asian[-1].time, "M5")]
    a = atr(m15)
    tolerance = max((a or 0.0) * LEVEL_TOLERANCE_ATR, 0.01)
    highs, lows = swing_points(m15, 2, 2)
    for idx, price in highs[-20:]:
        levels.append(_level("BUY_SIDE", price, "SWING_HIGH", m15[idx].time, "M15"))
    for idx, price in lows[-20:]:
        levels.append(_level("SELL_SIDE", price, "SWING_LOW", m15[idx].time, "M15"))
    for price in equal_levels(highs[-20:], tolerance):
        levels.append(_level("BUY_SIDE", price, "EQH", m15[-1].time, "M15"))
    for price in equal_levels(lows[-20:], tolerance):
        levels.append(_level("SELL_SIDE", price, "EQL", m15[-1].time, "M15"))
    unique = {}
    for x in levels:
        unique[(x["kind"], x["price"], x["source"])] = x
    levels = sorted(unique.values(), key=lambda x: (x["kind"], abs(x["price"] - m5[-1].close)))
    return {"status": "MAPPED" if levels else "NO_LEVELS", "as_of": m5[-1].time,
            "levels": levels, "level_count": len(levels),
            "coverage": {"previous_day_complete": False, "asian_session_complete": asian_complete,
                         "asian_window_muscat": [ASIAN_START_HOUR, ASIAN_END_HOUR],
                         "status": "PROVISIONAL_NOT_ATTESTED"},
            "parameters": {"level_tolerance_atr": LEVEL_TOLERANCE_ATR,
                           "status": "PROVISIONAL_NOT_STRATEGY_ATTESTED"}}


def _candidate(level, setup, direction, model, entry, stop, candle, levels):
    risk = abs(entry - stop)
    magnets = sorted(
        {x["price"] for x in levels
         if (x["price"] > entry if direction == "BUY" else x["price"] < entry)},
        reverse=(direction == "SELL"))
    target1 = (magnets[0] - STOP_BUFFER if direction == "BUY" else magnets[0] + STOP_BUFFER) if magnets else None
    target2 = (magnets[1] - STOP_BUFFER if direction == "BUY" else magnets[1] + STOP_BUFFER) if len(magnets) > 1 else None
    return {"candidate_id": hashlib.sha256(
        f'{level["level_id"]}|{setup}|{model}|{candle.time}'.encode()).hexdigest()[:20],
        "level_id": level["level_id"], "level_source": level["source"],
        "setup": setup, "direction": direction, "entry_model": model,
        "entry": round(entry, 2), "stop": round(stop, 2),
        "stop_distance_points": round(risk, 2),
        "target1": round(target1, 2) if target1 is not None else None,
        "target2": round(target2, 2) if target2 is not None else None,
        "target1_rr": round(abs(target1 - entry) / risk, 3) if target1 is not None and risk > 0 else None,
        "trigger_time": candle.time,
        "invalidation": {"type": "CLOSED_CANDLE_BEYOND_TRIGGER_EXTREME",
                         "price": round(stop, 2)},
        "status": "DETECTED", "research_only": True, "actionable": False}


def detect_scenarios(m5, levels):
    """Detect aggressive triggers and genuinely subsequent confirmed retests.

    A CONFIRMED candidate always uses the prior closed candle as the setup
    trigger and the latest closed candle as a distinct retest/rejection candle.
    No same-candle confirmation is allowed.
    """
    if not _valid(m5, 16) or not isinstance(levels, list):
        return {"status": "UNAVAILABLE", "candidates": [], "reason": "Invalid M5/levels"}
    vol = atr(m5)
    if vol is None or vol <= 0:
        return {"status": "UNAVAILABLE", "candidates": [], "reason": "M5 ATR unavailable"}
    prior, cur = m5[-2], m5[-1]
    older = m5[-3]
    threshold = vol * BODY_ATR
    tol = max(vol * LEVEL_TOLERANCE_ATR, 0.01)
    cur_displacement = abs(cur.close - cur.open) >= threshold
    prior_displacement = abs(prior.close - prior.open) >= threshold
    found = []

    def add(level, setup, direction, model, entry, stop, candle):
        found.append(_candidate(level, setup, direction, model,
                                entry, stop, candle, levels))

    for level in levels:
        p = level["price"]
        if level["kind"] == "BUY_SIDE":
            # Fresh sweep: aggressive reversal candidate only.
            if cur_displacement and cur.high > p and cur.close < p and cur.close < cur.open:
                add(level, "SWEEP_REVERSAL", "SELL", "AGGRESSIVE",
                    (cur.open + cur.close) / 2, cur.high + STOP_BUFFER, cur)
            # Fresh accepted break: aggressive continuation candidate only.
            if (cur_displacement and prior.close <= p and cur.close > p
                    and cur.close > cur.open):
                add(level, "BREAK_FLIP", "BUY", "AGGRESSIVE",
                    (cur.open + cur.close) / 2, cur.low - STOP_BUFFER, cur)

            # Confirmed sweep reversal: prior candle swept and closed back
            # inside; current candle must retest the level and reject it.
            if (prior.high > p and prior.close < p and prior.close < prior.open
                    and cur.high >= p - tol and cur.high <= p + tol
                    and cur.close < p and cur.close < cur.open and cur_displacement):
                add(level, "SWEEP_REVERSAL", "SELL", "CONFIRMED",
                    cur.close, cur.high + STOP_BUFFER, cur)
            # Confirmed break continuation: prior candle closed through level;
            # current, distinct candle retests and closes back above.
            if (older.close <= p and prior.close > p and prior.close > prior.open
                    and prior_displacement and cur.low <= p + tol
                    and cur.close > p and cur.close > cur.open and cur_displacement):
                add(level, "BREAK_FLIP", "BUY", "CONFIRMED",
                    cur.close, cur.low - STOP_BUFFER, cur)
        elif level["kind"] == "SELL_SIDE":
            if cur_displacement and cur.low < p and cur.close > p and cur.close > cur.open:
                add(level, "SWEEP_REVERSAL", "BUY", "AGGRESSIVE",
                    (cur.open + cur.close) / 2, cur.low - STOP_BUFFER, cur)
            if (cur_displacement and prior.close >= p and cur.close < p
                    and cur.close < cur.open):
                add(level, "BREAK_FLIP", "SELL", "AGGRESSIVE",
                    (cur.open + cur.close) / 2, cur.high + STOP_BUFFER, cur)

            if (prior.low < p and prior.close > p and prior.close > prior.open
                    and cur.low <= p + tol and cur.low >= p - tol
                    and cur.close > p and cur.close > cur.open and cur_displacement):
                add(level, "SWEEP_REVERSAL", "BUY", "CONFIRMED",
                    cur.close, cur.low - STOP_BUFFER, cur)
            if (older.close >= p and prior.close < p and prior.close < prior.open
                    and prior_displacement and cur.high >= p - tol
                    and cur.close < p and cur.close < cur.open and cur_displacement):
                add(level, "BREAK_FLIP", "SELL", "CONFIRMED",
                    cur.close, cur.high + STOP_BUFFER, cur)

    dedup = {x["candidate_id"]: x for x in found}
    return {"status": "CANDIDATES" if dedup else "NO_CANDIDATE",
            "candidate_count": len(dedup), "candidates": list(dedup.values()),
            "research_only": True, "actionable": False,
            "parameters": {"body_atr": BODY_ATR, "level_tolerance_atr": LEVEL_TOLERANCE_ATR,
                           "stop_buffer_points": STOP_BUFFER,
                           "confirmed_requires_subsequent_retest": True,
                           "status": "PROVISIONAL_NOT_STRATEGY_ATTESTED"}}


def location_and_risk_gate(candidate, zones, contract_spec=None):
    """Engine 4. Hard location veto + stop cap + attested USD sizing.

    Contract spec must state USD value per XAUUSD price point per lot and be
    independently attested. Without it, the $15 sizing gate is UNAVAILABLE.
    """
    if not isinstance(candidate, dict) or candidate.get("direction") not in ("BUY", "SELL"):
        return {"status": "UNAVAILABLE", "reason": "Invalid candidate"}
    direction, entry, stop = candidate["direction"], candidate["entry"], candidate["stop"]
    for zone in zones or []:
        if not isinstance(zone, dict) or zone.get("kind") not in ("DEMAND", "SUPPLY"):
            continue
        if zone.get("invalidated", False):
            continue
        low, high = zone.get("low"), zone.get("high")
        if not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or low > high:
            return {"status": "UNAVAILABLE", "reason": "Invalid active zone geometry"}
        if low <= entry <= high and ((zone["kind"] == "DEMAND" and direction == "SELL") or
                                     (zone["kind"] == "SUPPLY" and direction == "BUY")):
            return {"status": "BLOCKED_LOCATION", "reason": f'{direction} prohibited inside {zone["kind"]} zone',
                    "candidate_id": candidate.get("candidate_id")}
    distance = abs(entry - stop)
    target1 = candidate.get("target1")
    if not isinstance(target1, (int, float)) or isinstance(target1, bool):
        return {"status": "BLOCKED_TARGET", "reason": "No mapped opposing liquidity target"}
    if (direction == "BUY" and target1 <= entry) or (direction == "SELL" and target1 >= entry):
        return {"status": "BLOCKED_TARGET", "reason": "Target is not in trade direction"}
    if distance <= 0 or abs(target1 - entry) / distance < 1.4:
        return {"status": "BLOCKED_TARGET", "reason": "TP1 reward/risk is below 1.40"}
    if distance <= 0 or distance > MAX_STOP_POINTS:
        return {"status": "BLOCKED_STOP", "reason": "Stop distance outside 0-11 point hard cap",
                "stop_distance_points": round(distance, 2)}
    if not isinstance(contract_spec, dict) or contract_spec.get("attested") is not True:
        return {"status": "UNAVAILABLE", "reason": "Broker contract value per point is not independently attested; $15 cap cannot be calculated"}
    value = contract_spec.get("usd_per_point_per_lot")
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return {"status": "UNAVAILABLE", "reason": "Invalid attested USD-per-point contract value"}
    max_lots = MAX_RISK_USD / (distance * value)
    return {"status": "RESEARCH_PASS", "stop_distance_points": round(distance, 2),
            "max_risk_usd": MAX_RISK_USD, "max_position_lots": round(max_lots, 6),
            "contract_spec_id": contract_spec.get("evidence_id"),
            "actionable": False, "research_only": True}


def audit_opportunities(candidates, outcomes):
    """Engine 5. Preserve all detections, including unfilled/missed movement."""
    rows = []
    outcomes = outcomes if isinstance(outcomes, dict) else {}
    for c in candidates if isinstance(candidates, list) else []:
        result = outcomes.get(c.get("candidate_id"), {})
        rows.append({"candidate_id": c.get("candidate_id"), "level_id": c.get("level_id"),
                     "setup": c.get("setup"), "direction": c.get("direction"),
                     "entry_model": c.get("entry_model"),
                     "status": result.get("status", "UNRESOLVED"),
                     "filled": result.get("filled"), "exit_r": result.get("exit_r"),
                     "mfe_points": result.get("mfe_points"), "mae_points": result.get("mae_points"),
                     "missed_move_points": result.get("missed_move_points"),
                     "miss_reason": result.get("miss_reason"),
                     "research_only": True})
    return {"candidate_count": len(rows),
            "filled_count": sum(row["filled"] is True for row in rows),
            "missed_count": sum(row["status"] in ("NO_FILL", "MISSED") for row in rows),
            "unresolved_count": sum(row["status"] == "UNRESOLVED" for row in rows),
            "records": rows, "status": "RESEARCH_ONLY"}


def evaluate_opportunity_radar(candles_by_tf, zones=None, contract_spec=None, outcomes=None):
    """Run all five engines; detection remains visible when permission is blocked."""
    mapped = liquidity_map(candles_by_tf)
    if mapped["status"] != "MAPPED":
        return {"status": "UNAVAILABLE", "liquidity_map": mapped, "candidates": [],
                "audit": audit_opportunities([], outcomes), "actionable": False}
    detected = detect_scenarios(candles_by_tf["M5"], mapped["levels"])
    candidates = detected.get("candidates", [])
    auto_zones = []
    m15 = candles_by_tf["M15"]
    m15_atr = atr(m15)
    if m15_atr is not None:
        for zone in detect_supply_demand_zones(m15, "M15", m15_atr):
            auto_zones.append({"kind": zone.kind, "low": zone.low, "high": zone.high,
                               "invalidated": zone.invalidated, "formed_at": zone.formed_at})
    all_zones = auto_zones + (zones or [])
    permissions = [{"candidate_id": c["candidate_id"],
                    "gate": location_and_risk_gate(c, all_zones, contract_spec)}
                   for c in candidates]
    return {"status": detected["status"], "liquidity_map": mapped,
            "detection": detected, "candidates": candidates,
            "permissions": permissions, "audit": audit_opportunities(candidates, outcomes),
            "engines": {"liquidity_map": "RAN", "two_way_scenarios": "RAN",
                        "dual_entry_models": "RAN", "location_risk_gate": "RAN",
                        "missed_opportunity_audit": "RAN"},
            "research_only": True, "actionable": False}
