"""Causal replay diagnostics for independent MARKET RADAR observations.

Future candles are used only to label post-event excursions. They never enter
the event detector's prefix. This is not a trade/PnL backtest: no entry model,
fills, spread, slippage, commission, or stop/target rules are assumed.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import math

from friday2_market_radar import scan_market_events
from friday2_transition_intelligence import analyze_transition_sequences
from friday2_event_lifecycle import build_event_lifecycles
from friday2_framework_intelligence import aggregate_framework_evidence
from friday2_framework_adapters import adapt_framework_reports
from friday2_source_independence import audit_framework_source_independence
from friday2_regime_conditioned_framework_validation import validate_frameworks_by_regime
from friday2_adaptive_evidence_weighting import derive_adaptive_evidence_weights
from friday2_adaptive_weight_stability import audit_adaptive_weight_stability


def replay_market_radar(candles, levels, horizon=12, proximity_range_fraction=0.50,
                        max_gap_seconds=None, confirmation_closes=1,
                        framework_observations=None, framework_reports=None,
                        framework_metadata=None, framework_bars=None,
                        framework_source_registry=None, framework_snapshots=None,
                        framework_timeframe=None, adaptive_evidence_history=None,
                        adaptive_evidence_regime=None, adaptive_evidence_as_of=None,
                        adaptive_weight_snapshots=None, adaptive_weight_drift_tolerance=None):
    """Replay every eligible candle prefix and label event excursions.

    levels must contain provenance and formed_at. Each event is generated
    using only candles available through its decision candle. Events without
    a complete future horizon are excluded from outcome summaries.
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError("horizon must be a positive integer")
    if not isinstance(candles, list) or not isinstance(levels, list):
        raise ValueError("candles and levels must be lists")
    if (isinstance(confirmation_closes, bool)
            or not isinstance(confirmation_closes, int)
            or confirmation_closes < 1):
        raise ValueError("confirmation_closes must be a positive integer")
    if max_gap_seconds is not None:
        try:
            valid_gap = (not isinstance(max_gap_seconds, bool)
                         and isinstance(max_gap_seconds, (int, float))
                         and math.isfinite(max_gap_seconds)
                         and max_gap_seconds > 0)
        except (TypeError, ValueError, OverflowError):
            valid_gap = False
        if not valid_gap:
            raise ValueError("max_gap_seconds must be a finite positive number or None")
    if len(candles) < 5 + horizon:
        return {"status": "INSUFFICIENT_HISTORY", "events": [],
                "summary": {}, "research_only": True, "trade_metrics_available": False}

    # Validate the complete archive before using its tail as future labels.
    # Prefix-only validation would miss malformed/out-of-order candles that
    # appear solely inside the forward-label horizon.
    archive_check = scan_market_events(
        candles, levels, proximity_range_fraction=proximity_range_fraction)
    if archive_check["status"] == "UNAVAILABLE":
        return {"status": "UNAVAILABLE", "reason": archive_check["reason"],
                "events": [], "summary": {}, "research_only": True,
                "trade_metrics_available": False}

    if max_gap_seconds is not None:
        for index, (left, right) in enumerate(zip(candles, candles[1:]), start=1):
            gap = (datetime.fromisoformat(str(right.time).replace("Z", "+00:00"))
                   - datetime.fromisoformat(str(left.time).replace("Z", "+00:00"))).total_seconds()
            if gap > max_gap_seconds:
                return {"status": "UNAVAILABLE",
                        "reason": "Candle gap exceeds max_gap_seconds at index " + str(index),
                        "events": [], "summary": {}, "research_only": True,
                        "trade_metrics_available": False,
                        "gap_check": {"max_gap_seconds": max_gap_seconds,
                                      "observed_gap_seconds": gap, "index": index}}

    # Keep a causal lifecycle state for each supplied level. A level is
    # evaluated only after its formation candle; the current decision candle
    # is scanned first so a close-through can still be recorded as a break
    # candidate, then the level is retired for subsequent decisions.
    level_states = []
    for raw in levels:
        try:
            price = raw.get("price")
            if (isinstance(price, bool) or not isinstance(price, (int, float))
                    or not math.isfinite(price) or price <= 0):
                continue
            formed_at = datetime.fromisoformat(
                str(raw["formed_at"]).replace("Z", "+00:00"))
            if formed_at.tzinfo is None or formed_at.utcoffset() is None:
                continue
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue
        level_states.append({
            "raw": raw, "price": float(price), "kind": raw["kind"],
            "formed_at": formed_at, "active": raw.get("active", True) is True,
            "consecutive": 0,
        })

    def advance_lifecycle(candle):
        stamp = datetime.fromisoformat(str(candle.time).replace("Z", "+00:00"))
        for state in level_states:
            if not state["active"] or stamp <= state["formed_at"]:
                continue
            beyond = (candle.close > state["price"]
                      if state["kind"] == "BUY_SIDE"
                      else candle.close < state["price"])
            state["consecutive"] = state["consecutive"] + 1 if beyond else 0
            if state["consecutive"] >= confirmation_closes:
                state["active"] = False

    seen = set()
    records = []
    # Seed lifecycle only with bars strictly before the first decision candle.
    for prior_candle in candles[:4]:
        advance_lifecycle(prior_candle)
    for index in range(4, len(candles) - horizon):
        # The detector reads only the latest candle, its predecessor, and
        # the four-bar local baseline. The complete archive was validated
        # above, so replay can pass this exact five-candle causal window
        # instead of repeatedly rescanning every historical prefix.
        snapshot_levels = [
            {**state["raw"], "active": state["active"]}
            for state in level_states
        ]
        snapshot = scan_market_events(
            candles[index - 4:index + 1], snapshot_levels,
            proximity_range_fraction=proximity_range_fraction)
        if snapshot["status"] == "UNAVAILABLE":
            return {"status": "UNAVAILABLE", "reason": snapshot["reason"],
                    "events": [], "summary": {}, "research_only": True,
                    "trade_metrics_available": False}
        advance_lifecycle(candles[index])
        future = candles[index + 1:index + 1 + horizon]
        entry = float(candles[index].close)
        future_high = max(float(c.high) for c in future)
        future_low = min(float(c.low) for c in future)
        for event in snapshot["events"]:
            if event["event_id"] in seen:
                continue
            seen.add(event["event_id"])
            kind = event["event_type"]
            if kind == "SELL_SIDE_SWEEP_REJECTION":
                direction = "UP"
            elif kind == "BUY_SIDE_SWEEP_REJECTION":
                direction = "DOWN"
            elif kind == "RANGE_EXPANSION_DISPLACEMENT":
                direction = event.get("evidence", {}).get("direction", "FLAT")
            elif kind == "BUY_SIDE_BREAK_ACCEPTANCE_CANDIDATE":
                direction = "UP"
            elif kind == "SELL_SIDE_BREAK_ACCEPTANCE_CANDIDATE":
                direction = "DOWN"
            else:
                direction = "UNRESOLVED"
            if direction == "UP":
                mfe, mae = max(0.0, future_high - entry), max(0.0, entry - future_low)
            elif direction == "DOWN":
                mfe, mae = max(0.0, entry - future_low), max(0.0, future_high - entry)
            else:
                mfe = mae = None
            records.append({
                **event, "decision_index": index, "horizon_bars": horizon,
                "label_start_time": future[0].time,
                "label_end_time": future[-1].time,
                "directional_hypothesis": direction,
                "directional_mfe_points": None if mfe is None else round(mfe, 5),
                "directional_mae_points": None if mae is None else round(mae, 5),
                "label_type": "EXCURSION_ONLY_NOT_TRADE_OUTCOME",
            })

    # Group decision candles whose forward-label windows overlap. Two
    # horizons overlap when their decision indices differ by less than the
    # horizon length. This is a dependence diagnostic, not an independence
    # correction or a claim that clusters are statistically independent.
    decision_indices = sorted({record["decision_index"] for record in records})
    cluster_for_index = {}
    cluster_id = -1
    previous_index = None
    for decision_index in decision_indices:
        if previous_index is None or decision_index - previous_index >= horizon:
            cluster_id += 1
        cluster_for_index[decision_index] = cluster_id
        previous_index = decision_index
    cluster_sizes = defaultdict(int)
    cluster_bounds = {}
    for record in records:
        cluster_id = cluster_for_index[record["decision_index"]]
        record["overlap_cluster_id"] = cluster_id
        cluster_sizes[cluster_id] += 1
        bounds = cluster_bounds.setdefault(cluster_id, {
            "start_decision_index": record["decision_index"],
            "end_decision_index": record["decision_index"],
            "label_start_time": record["label_start_time"],
            "label_end_time": record["label_end_time"],
        })
        bounds["start_decision_index"] = min(
            bounds["start_decision_index"], record["decision_index"])
        bounds["end_decision_index"] = max(
            bounds["end_decision_index"], record["decision_index"])
        record_start = datetime.fromisoformat(
            record["label_start_time"].replace("Z", "+00:00"))
        bounds_start = datetime.fromisoformat(
            bounds["label_start_time"].replace("Z", "+00:00"))
        if record_start < bounds_start:
            bounds["label_start_time"] = record["label_start_time"]
        record_end = datetime.fromisoformat(
            record["label_end_time"].replace("Z", "+00:00"))
        bounds_end = datetime.fromisoformat(
            bounds["label_end_time"].replace("Z", "+00:00"))
        if record_end > bounds_end:
            bounds["label_end_time"] = record["label_end_time"]

    grouped = defaultdict(list)
    for record in records:
        grouped[record["event_type"]].append(record)
    summary = {}
    for kind, group in sorted(grouped.items()):
        measured = [r for r in group if r["directional_mfe_points"] is not None]
        summary[kind] = {
            "event_count": len(group),
            "overlap_cluster_count": len({r["overlap_cluster_id"] for r in group}),
            "directional_excursion_count": len(measured),
            "mean_directional_mfe_points": (
                round(sum(r["directional_mfe_points"] for r in measured) / len(measured), 5)
                if measured else None),
            "mean_directional_mae_points": (
                round(sum(r["directional_mae_points"] for r in measured) / len(measured), 5)
                if measured else None),
        }
    transition_replay = analyze_transition_sequences(candles, levels)
    level_events = [event for event in records if all(
        key in event for key in ("level_price", "level_kind", "level_source", "level_provenance"))]
    event_lifecycle = build_event_lifecycles(level_events, as_of=candles[-1].time)
    framework_adapter = None
    if framework_reports is not None and framework_observations is not None:
        framework_adapter = {"status": "UNAVAILABLE", "observations": [],
                             "reason": "Supply normalized observations or framework reports, not both.",
                             "research_only": True, "actionable": False}
        framework_intelligence = {
            "status": "UNAVAILABLE", "alignment": "INSUFFICIENT",
            "direction": "UNRESOLVED", "frameworks": [], "observations": [],
            "reason": framework_adapter["reason"],
            "research_only": True, "actionable": False,
        }
    elif framework_reports is not None:
        framework_adapter = adapt_framework_reports(
            framework_reports, framework_metadata, framework_bars)
        if framework_adapter.get("status") == "READY":
            framework_intelligence = aggregate_framework_evidence(
                framework_adapter["observations"], as_of=candles[-1].time)
        else:
            framework_intelligence = {
                "status": "UNAVAILABLE", "alignment": "INSUFFICIENT",
                "direction": "UNRESOLVED", "frameworks": [], "observations": [],
                "reason": framework_adapter.get("reason", "Framework adapter unavailable."),
                "research_only": True, "actionable": False,
            }
    else:
        framework_intelligence = aggregate_framework_evidence(
            [] if framework_observations is None else framework_observations,
            as_of=candles[-1].time)
    framework_source_audit = None
    if framework_source_registry is not None:
        if (framework_intelligence.get("status") == "READY"
                and framework_intelligence.get("observations")):
            framework_source_audit = audit_framework_source_independence(
                framework_intelligence.get("observations", []), framework_source_registry)
        else:
            framework_source_audit = {
                "status": "UNAVAILABLE", "groups": [], "frameworks": [],
                "independent_source_groups": None,
                "reason": "Framework evidence is unavailable; source independence cannot be audited.",
                "research_only": True, "actionable": False,
            }
    regime_conditioned_validation = None
    if framework_snapshots is not None or framework_timeframe is not None:
        if framework_snapshots is None or framework_timeframe is None:
            regime_conditioned_validation = {
                "status": "UNAVAILABLE",
                "reason": "Both framework_snapshots and framework_timeframe are required.",
                "groups": [], "summary": {}, "research_only": True,
                "probabilities_available": False, "trade_metrics_available": False,
            }
        else:
            regime_conditioned_validation = validate_frameworks_by_regime(
                candles, framework_snapshots, framework_timeframe, horizon=horizon,
                max_gap_seconds=max_gap_seconds)
    adaptive_evidence_weights = None
    if (adaptive_evidence_history is not None or adaptive_evidence_regime is not None
            or adaptive_evidence_as_of is not None):
        if (adaptive_evidence_history is None or adaptive_evidence_regime is None
                or adaptive_evidence_as_of is None or framework_source_audit is None):
            adaptive_evidence_weights = {
                "status": "UNAVAILABLE",
                "reason": "Historical evidence, regime, as_of and a verified source audit are all required.",
                "regime": adaptive_evidence_regime if isinstance(adaptive_evidence_regime, str) else "UNRESOLVED",
                "weights": [], "sample_count": 0, "research_only": True,
                "actionable": False, "probabilities_available": False,
            }
        else:
            adaptive_evidence_weights = derive_adaptive_evidence_weights(
                adaptive_evidence_history, framework_source_audit,
                adaptive_evidence_as_of, adaptive_evidence_regime)

    adaptive_weight_stability = None
    if adaptive_weight_snapshots is not None or adaptive_weight_drift_tolerance is not None:
        if adaptive_weight_snapshots is None:
            adaptive_weight_stability = {
                "status": "UNAVAILABLE",
                "reason": "Chronological adaptive_weight_snapshots are required.",
                "snapshot_count": 0, "comparisons": [], "research_only": True,
                "actionable": False, "probabilities_available": False,
            }
        else:
            adaptive_weight_stability = audit_adaptive_weight_stability(
                adaptive_weight_snapshots,
                max_abs_weight_drift=adaptive_weight_drift_tolerance)

    transition_summary = {}
    if transition_replay.get("status") == "READY":
        for sequence in transition_replay.get("sequences", []):
            state = sequence.get("status", "UNKNOWN")
            transition_summary[state] = transition_summary.get(state, 0) + 1

    return {
        "status": "REPLAYED", "decision_count": len(candles) - horizon - 4,
        "event_count": len(records), "events": records, "summary": summary,
        "transition_sequences": transition_replay,
        "transition_summary": transition_summary,
        "event_lifecycle": event_lifecycle,
        "framework_intelligence": framework_intelligence,
        "framework_adapter": framework_adapter,
        "framework_source_audit": framework_source_audit,
        "regime_conditioned_framework_validation": regime_conditioned_validation,
        "adaptive_evidence_weights": adaptive_evidence_weights,
        "adaptive_weight_stability": adaptive_weight_stability,
        "overlap_diagnostics": {
            "cluster_count": len(cluster_sizes),
            "max_events_in_cluster": max(cluster_sizes.values(), default=0),
            "clusters": [
                {"cluster_id": cluster_id, **cluster_bounds[cluster_id],
                 "event_count": cluster_sizes[cluster_id]}
                for cluster_id in sorted(cluster_bounds)
            ],
            "definition": "Decision candles are clustered when forward-label windows overlap",
            "clusters_are_independent": False,
        },
        "gap_check": {"enabled": max_gap_seconds is not None,
                      "max_gap_seconds": max_gap_seconds},
        "limitations": [
            "MFE/MAE are directional excursions from event-candle close, not trade results",
            "overlapping event horizons are retained and are not independent samples",
            "no fills, spread, slippage, commission, swap, or execution constraints",
            "OHLC-only data cannot establish order flow or hidden institutional activity",
            "Framework agreement is unavailable until provenance-tagged framework observations are supplied",
        ],
        "research_only": True, "trade_metrics_available": False,
    }
