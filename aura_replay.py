"""Causal historical candle replay for AURA's research observers.

Every decision is rebuilt from the prefix ending at that candle's close.
This is an observation replay, not a trading backtest: it has no fills, PnL,
cost model, probability calibration, or actionable output.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from aura_adapters import momentum_finding
from aura_context import analyse_timeframe
from aura_market_data import validate_market_data
from aura_momentum import detect_momentum_expansion
from aura_reasoning import Finding, AURAVerdict, reason_over_market
from aura_structure import detect_price_events


@dataclass(frozen=True)
class ReplayObservation:
    index: int
    close_time: str
    close: float
    trend: str
    volatility: str
    structure_event: str | None
    momentum_direction: str | None
    verdict: AURAVerdict
    research_only: bool = True


@dataclass(frozen=True)
class AURAReplayReport:
    state: str
    instrument: str | None
    interval: str | None
    data_source_id: str | None
    bars_supplied: int
    warmup_bars: int
    observations: tuple[ReplayObservation, ...]
    reasons: tuple[str, ...]
    research_only: bool = True
    actionable: bool = False


def _structure_finding(event, source_id: str) -> Finding:
    if event is None:
        return Finding("price_structure", "NEUTRAL", "OBSERVED",
                       ("No new structure event on the latest closed candle.",), source_id)
    bullish = {"RANGE_BREAK_UP", "DOWNSWEEP_RECLAIM"}
    bearish = {"RANGE_BREAK_DOWN", "UPSWEEP_RECLAIM"}
    direction = ("BULLISH" if event.event in bullish else
                 "BEARISH" if event.event in bearish else "NEUTRAL")
    return Finding("price_structure", direction, "VERIFIED",
                   (event.event, event.explanation), source_id)


def replay_candles(bars: Sequence[Mapping], *, instrument: str, interval: str,
                   price_side: str, data_source_id: str,
                   volume_provenance: str = "UNAVAILABLE",
                   structure_lookback: int = 20,
                   max_gap_seconds: int | None = None) -> AURAReplayReport:
    """Replay validated candles causally, emitting research observations only."""
    supplied = len(bars) if isinstance(bars, (list, tuple)) else 0
    if (not isinstance(data_source_id, str) or not data_source_id.strip()
            or not isinstance(bars, (list, tuple))):
        return AURAReplayReport("UNAVAILABLE", instrument, interval,
                                data_source_id if isinstance(data_source_id, str) else None,
                                supplied, 31, (), ("Replay inputs are malformed.",))
    if len(bars) < 31:
        return AURAReplayReport("UNAVAILABLE", instrument, interval, data_source_id,
                                len(bars), 31, (), ("At least 31 closed candles are required.",))
    full_report = validate_market_data(
        bars, instrument=instrument, interval=interval, price_side=price_side,
        as_of=bars[-1].get("close_time") if isinstance(bars[-1], Mapping) else "",
        volume_provenance=volume_provenance,
        max_gap_seconds=max_gap_seconds)
    if full_report.state != "VERIFIED":
        return AURAReplayReport("UNAVAILABLE", instrument, interval, data_source_id,
                                len(bars), 31, (), full_report.issues)

    observations = []
    for index in range(30, len(bars)):
        current = bars[index]
        # The complete archive passed integrity validation once above. Each
        # detector receives only its required trailing window; no growing
        # history prefix is copied or rescanned inside the replay loop.
        context_window = bars[max(0, index - 39):index + 1]
        structure_window = bars[max(0, index - structure_lookback):index + 1]
        momentum_window = bars[max(0, index - 30):index + 1]
        context = analyse_timeframe(context_window, interval)
        structure = detect_price_events(structure_window, lookback=structure_lookback)
        momentum = detect_momentum_expansion(momentum_window)
        if (context is None or structure.state != "VERIFIED"
                or momentum.state != "VERIFIED"):
            return AURAReplayReport(
                "UNAVAILABLE", instrument, interval, data_source_id, len(bars), 31,
                tuple(observations),
                (f"Causal replay detector validation failed at bar {index}.",))
        current_event = structure.events[-1] if structure.events else None
        structure_item = _structure_finding(current_event, data_source_id)
        momentum_item = momentum_finding(momentum, source_id=data_source_id)
        context_direction = (context.trend if context.trend in {"BULLISH", "BEARISH"}
                             else "NEUTRAL")
        context_item = Finding(
            "trend_context", context_direction, "OBSERVED",
            (f"Trend={context.trend}; volatility={context.volatility}.",),
            data_source_id)
        verdict = reason_over_market(
            (structure_item, momentum_item, context_item),
            {"market_data": "VERIFIED", "session": "UNAVAILABLE",
             "news": "UNAVAILABLE", "execution": "UNAVAILABLE"})
        observations.append(ReplayObservation(
            index, current["close_time"], float(current["close"]),
            context.trend, context.volatility,
            current_event.event if current_event else None,
            momentum.event.direction if momentum.event else None,
            verdict))
    return AURAReplayReport(
        "VERIFIED", instrument, interval, data_source_id, len(bars), 31,
        tuple(observations),
        ("Replay used only candle prefixes ending at each observation close.",
         "Detectors share one OHLC evidence origin and cannot manufacture independent confirmation.",
         "Session and news gates were not supplied to this historical replay.",
         "No trade execution, PnL, costs, probability or live signal was calculated."))
