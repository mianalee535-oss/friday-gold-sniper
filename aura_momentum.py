"""A.U.R.A. causal momentum and volatility-expansion observations.

Uses only supplied, closed OHLC bars. A detected displacement is descriptive
price behaviour, not proof of order flow and not a trade instruction.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Mapping, Sequence


@dataclass(frozen=True)
class MomentumEvent:
    direction: str
    net_move: float
    net_move_atr: float
    latest_true_range: float
    baseline_true_range: float
    expansion_ratio: float
    body_fraction: float
    explanation: str
    research_only: bool = True
    confidence: str = "UNRATED"


@dataclass(frozen=True)
class MomentumReport:
    state: str
    event: MomentumEvent | None
    bars_scanned: int
    lookback: int
    baseline_period: int
    reasons: tuple[str, ...]
    research_only: bool = True


def _finite_number(value) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _valid_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, OverflowError):
        return None
    try:
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def detect_momentum_expansion(
    bars: Sequence[Mapping],
    *,
    lookback: int = 10,
    baseline_period: int = 20,
    min_move_atr: float = 0.5,
    expansion_multiple: float = 1.5,
    min_body_fraction: float = 0.5,
) -> MomentumReport:
    """Classify the latest bar against prior bars only; no future data is read."""
    if (not isinstance(lookback, int) or isinstance(lookback, bool) or lookback < 2
            or not isinstance(baseline_period, int) or isinstance(baseline_period, bool)
            or baseline_period < 5
            or any(isinstance(x, bool) or not isinstance(x, (int, float))
                   or not _finite_number(x) or x <= 0
                   for x in (min_move_atr, expansion_multiple))
            or isinstance(min_body_fraction, bool)
            or not isinstance(min_body_fraction, (int, float))
            or not _finite_number(min_body_fraction)
            or not 0 < min_body_fraction <= 1):
        return MomentumReport("UNAVAILABLE", None, 0, lookback if isinstance(lookback, int) else 0,
                              baseline_period if isinstance(baseline_period, int) else 0,
                              ("Detector parameters are invalid.",))
    required = max(lookback + 1, baseline_period + 1)
    if not isinstance(bars, (list, tuple)) or len(bars) < required:
        return MomentumReport("UNAVAILABLE", None,
                              len(bars) if isinstance(bars, (list, tuple)) else 0,
                              lookback, baseline_period,
                              ("Insufficient closed-bar history.",))

    clean = []
    previous_time = None
    for index, bar in enumerate(bars):
        if not isinstance(bar, Mapping):
            return MomentumReport("UNAVAILABLE", None, index, lookback, baseline_period,
                                  (f"Bar {index} is not a mapping.",))
        stamp = _valid_timestamp(bar.get("close_time"))
        values = [bar.get(k) for k in ("open", "high", "low", "close")]
        if (stamp is None or (previous_time is not None and stamp <= previous_time)
                or any(isinstance(v, bool) or not isinstance(v, (int, float))
                       or not _finite_number(v) for v in values)):
            return MomentumReport("UNAVAILABLE", None, index, lookback, baseline_period,
                                  (f"Bar {index} has invalid values or chronology.",))
        o, h, l, c = values
        if l > min(o, c) or h < max(o, c) or l > h:
            return MomentumReport("UNAVAILABLE", None, index, lookback, baseline_period,
                                  (f"Bar {index} has inconsistent OHLC.",))
        previous_time = stamp
        clean.append((o, h, l, c))

    true_ranges = []
    for i in range(1, len(clean)):
        _, high, low, close = clean[i]
        previous_close = clean[i - 1][3]
        true_ranges.append(max(high - low, abs(high - previous_close),
                               abs(low - previous_close)))
    baseline_values = true_ranges[-(baseline_period + 1):-1]
    baseline = sum(baseline_values) / baseline_period
    latest_tr = true_ranges[-1]
    prior_atr_values = true_ranges[-(lookback + 1):-1]
    atr = sum(prior_atr_values) / lookback
    start_close = clean[-(lookback + 1)][3]
    latest_open, latest_high, latest_low, latest_close = clean[-1]
    net_move = latest_close - start_close
    body_fraction = (abs(latest_close - latest_open) /
                     (latest_high - latest_low)) if latest_high > latest_low else 0.0
    direction = ("BULLISH" if net_move > 0 else
                 "BEARISH" if net_move < 0 else "NEUTRAL")
    move_atr = abs(net_move) / atr if atr > 0 else 0.0
    expansion = latest_tr / baseline if baseline > 0 else 0.0

    # Finite OHLC inputs may overflow during range, sum or ratio calculations.
    if not all(_finite_number(value) for value in
               (baseline, latest_tr, atr, net_move, body_fraction, move_atr, expansion)):
        return MomentumReport("UNAVAILABLE", None, len(clean), lookback, baseline_period,
                              ("Derived momentum metrics are non-finite.",))

    if (direction == "NEUTRAL" or move_atr < min_move_atr
            or expansion < expansion_multiple or body_fraction < min_body_fraction):
        return MomentumReport("VERIFIED", None, len(clean), lookback, baseline_period,
                              ("No qualifying directional displacement on the latest closed bar.",))
    event = MomentumEvent(
        direction, net_move, move_atr, latest_tr, baseline, expansion, body_fraction,
        "Latest closed bar shows directional range expansion with a meaningful body; "
        "this is price-only evidence, not proof of order flow.")
    return MomentumReport("VERIFIED", event, len(clean), lookback, baseline_period,
                          ("All thresholds were evaluated using the latest closed bar and prior history.",))
