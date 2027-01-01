"""Offline, no-lookahead outcome auditing for timestamped Radar predictions.

This module grades already-issued research predictions against later candles.
It never generates predictions and must not be used as an in-sample optimizer.
"""
from __future__ import annotations

from datetime import datetime
import math


def _stamp(value):
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("timezone-aware timestamps required")
    return stamp


def _finite_positive(value):
    try:
        return (not isinstance(value, bool)
                and isinstance(value, (int, float))
                and math.isfinite(value) and value > 0)
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_candle(candle):
    try:
        values = (candle.open, candle.high, candle.low, candle.close)
        return (all(_finite_positive(v) for v in values)
                and candle.low <= min(candle.open, candle.close)
                <= max(candle.open, candle.close) <= candle.high)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False


def audit_prediction_outcomes(candles, predictions):
    """Grade predictions using only candles strictly after each issued_at.

    Required prediction fields: id, issued_at, direction, entry, stop, target,
    horizon_bars. If stop and target are touched in the same candle, outcome
    is AMBIGUOUS rather than choosing a favourable intrabar sequence.
    """
    unavailable = {"status": "UNAVAILABLE", "outcomes": [],
                   "summary": {}, "research_only": True, "actionable": False}
    if not isinstance(candles, list) or not isinstance(predictions, list):
        return {**unavailable, "reason": "Candles and predictions must be lists"}
    if not candles:
        return {**unavailable, "reason": "At least one candle is required"}

    stamps = []
    previous = None
    for index, candle in enumerate(candles):
        if not _valid_candle(candle):
            return {**unavailable, "reason": "Invalid OHLC at candle " + str(index)}
        try:
            stamp = _stamp(candle.time)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Invalid candle timestamp at " + str(index)}
        if previous is not None and stamp <= previous:
            return {**unavailable, "reason": "Candles must be strictly chronological"}
        stamps.append(stamp)
        previous = stamp

    outcomes = []
    seen = set()
    for index, prediction in enumerate(predictions):
        if not isinstance(prediction, dict):
            return {**unavailable, "reason": "Invalid prediction record at " + str(index)}
        required = ("id", "issued_at", "direction", "entry", "stop", "target", "horizon_bars")
        if any(key not in prediction for key in required):
            return {**unavailable, "reason": "Missing prediction fields at " + str(index)}
        identity = prediction["id"]
        if not isinstance(identity, str) or not identity or identity in seen:
            return {**unavailable, "reason": "Prediction IDs must be unique non-empty strings"}
        seen.add(identity)
        direction = prediction["direction"]
        entry, stop, target = prediction["entry"], prediction["stop"], prediction["target"]
        horizon = prediction["horizon_bars"]
        if direction not in ("UP", "DOWN"):
            return {**unavailable, "reason": "Prediction direction must be UP or DOWN"}
        if not all(_finite_positive(x) for x in (entry, stop, target)):
            return {**unavailable, "reason": "Prediction prices must be finite and positive"}
        if (isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1):
            return {**unavailable, "reason": "horizon_bars must be a positive integer"}
        if not (stop < entry < target if direction == "UP"
                else target < entry < stop):
            return {**unavailable, "reason": "Stop, entry and target are inconsistent with direction"}
        try:
            issued = _stamp(prediction["issued_at"])
        except (TypeError, ValueError, OverflowError):
            return {**unavailable, "reason": "Prediction issued_at must be timezone-aware"}
        if issued > stamps[-1]:
            return {**unavailable, "reason": "Prediction issued after available candle history"}

        later = [(candle, stamp) for candle, stamp in zip(candles, stamps)
                 if stamp > issued]
        checked = later[:horizon]
        outcome = "INCOMPLETE"
        resolved_at = None
        if len(checked) == horizon:
            outcome = "EXPIRED"
            for candle, stamp in checked:
                if direction == "UP":
                    target_hit = candle.high >= target
                    stop_hit = candle.low <= stop
                else:
                    target_hit = candle.low <= target
                    stop_hit = candle.high >= stop
                if target_hit and stop_hit:
                    outcome, resolved_at = "AMBIGUOUS", candle.time
                    break
                if target_hit:
                    outcome, resolved_at = "HIT_TARGET", candle.time
                    break
                if stop_hit:
                    outcome, resolved_at = "HIT_STOP", candle.time
                    break
        outcomes.append({"prediction_id": identity, "direction": direction,
                         "issued_at": prediction["issued_at"], "outcome": outcome,
                         "resolved_at": resolved_at, "bars_observed": len(checked),
                         "horizon_bars": horizon})

    counts = {name: sum(1 for item in outcomes if item["outcome"] == name)
              for name in ("HIT_TARGET", "HIT_STOP", "EXPIRED", "AMBIGUOUS", "INCOMPLETE")}
    resolved = counts["HIT_TARGET"] + counts["HIT_STOP"]
    return {"status": "AUDITED", "outcomes": outcomes,
            "summary": {**counts, "resolved_directional": resolved,
                        "target_rate_among_resolved": (
                            counts["HIT_TARGET"] / resolved if resolved else None)},
            "method": {"future_bars_only": True,
                       "same_bar_target_stop": "AMBIGUOUS",
                       "incomplete_horizons_excluded": True},
            "research_only": True, "actionable": False}
