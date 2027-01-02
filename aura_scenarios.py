"""A.U.R.A. conditional two-sided scenario map.

Levels are research hypotheses derived from a supplied context snapshot.
They are not entries, targets guaranteed to trade, or financial advice.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite
from typing import Any

@dataclass(frozen=True)
class ConditionalScenario:
    direction: str
    trigger_condition: str
    trigger_level: float
    invalidation_level: float
    reference_target_zone: tuple[float, float]
    status: str
    rationale: str
    research_only: bool = True

@dataclass(frozen=True)
class ScenarioMap:
    state: str
    bullish: ConditionalScenario | None
    bearish: ConditionalScenario | None
    note: str = "Both paths are conditional; no probability or execution instruction is produced."


def _finite_number(value) -> bool:
    try:
        return isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def build_scenarios(context: Any) -> ScenarioMap:
    """Create symmetric alternatives from a validated TimeframeContext-like object."""
    try:
        close = context.close
        atr = context.atr
        high = context.range_high
        low = context.range_low
        bars_used = context.bars_used
    except (AttributeError, TypeError):
        return ScenarioMap("UNAVAILABLE", None, None, "Context fields are missing.")
    values = (close, atr, high, low)
    if (any(isinstance(x, bool) or not isinstance(x, (int, float)) or not _finite_number(x)
            for x in values)
            or not isinstance(bars_used, int) or isinstance(bars_used, bool)
            or bars_used < 30 or atr <= 0 or high <= low
            or not low <= close <= high):
        return ScenarioMap("UNAVAILABLE", None, None, "Context values failed validation.")
    bullish_targets = (high + atr, high + 1.5 * atr)
    bearish_targets = (low - 1.5 * atr, low - atr)
    if not all(_finite_number(value) for value in (*bullish_targets, *bearish_targets)):
        return ScenarioMap("UNAVAILABLE", None, None,
                           "Derived target levels are non-finite.")
    bullish = ConditionalScenario(
        "BULLISH", "A fully closed candle closes above the mapped range high.",
        high, low, bullish_targets, "WAITING_FOR_TRIGGER",
        "Upside continuation is only considered after a close-confirmed range break.")
    bearish = ConditionalScenario(
        "BEARISH", "A fully closed candle closes below the mapped range low.",
        low, high, bearish_targets, "WAITING_FOR_TRIGGER",
        "Downside continuation is only considered after a close-confirmed range break.")
    return ScenarioMap("VERIFIED", bullish, bearish)
