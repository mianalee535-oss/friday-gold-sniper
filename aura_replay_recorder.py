"""Batch recorder for AURA causal replay observations."""
from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
from math import isfinite

from aura_ledger import ALLOWED_STATES
from aura_ledger_store import LedgerStoreReport, append_ledger_batch


def record_replay_observations(path, report, *, detector_versions: Mapping,
                              market_snapshot: Mapping) -> LedgerStoreReport:
    """Atomically persist every research-only replay observation as one batch."""
    if (getattr(report, "state", None) != "VERIFIED"
            or getattr(report, "research_only", None) is not True
            or getattr(report, "actionable", None) is not False):
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Only verified, non-actionable replay reports can be recorded.",))
    instrument = getattr(report, "instrument", None)
    source_id = getattr(report, "data_source_id", None)
    observations = getattr(report, "observations", None)
    if (not isinstance(instrument, str) or not instrument.strip()
            or not isinstance(source_id, str) or not source_id.strip()
            or not isinstance(observations, (tuple, list))
            or not isinstance(detector_versions, Mapping)
            or not isinstance(market_snapshot, Mapping)):
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Replay provenance or recorder inputs are malformed.",))
    try:
        version_hash = hashlib.sha256(json.dumps(
            dict(detector_versions), sort_keys=True, ensure_ascii=False,
            allow_nan=False).encode("utf-8")).hexdigest()[:12]
    except (TypeError, ValueError, OverflowError):
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Detector version metadata is not finite JSON.",))

    records = []
    for position, observation in enumerate(observations, start=1):
        verdict = getattr(observation, "verdict", None)
        index = getattr(observation, "index", None)
        close_time = getattr(observation, "close_time", None)
        close = getattr(observation, "close", None)
        trend = getattr(observation, "trend", None)
        volatility = getattr(observation, "volatility", None)
        structure_event = getattr(observation, "structure_event", None)
        momentum_direction = getattr(observation, "momentum_direction", None)
        families = ("supporting_families", "opposing_families",
                    "unavailable_families", "reasons")
        if (not isinstance(index, int) or isinstance(index, bool) or index < 0
                or not isinstance(close_time, str)
                or isinstance(close, bool) or not isinstance(close, (int, float))
                or not isfinite(close)
                or not isinstance(trend, str) or not isinstance(volatility, str)
                or (structure_event is not None and not isinstance(structure_event, str))
                or (momentum_direction is not None and not isinstance(momentum_direction, str))
                or getattr(observation, "research_only", None) is not True
                or not verdict or getattr(verdict, "research_only", None) is not True
                or getattr(verdict, "actionable", None) is not False
                or not isinstance(getattr(verdict, "state", None), str)
                or verdict.state not in ALLOWED_STATES
                or not isinstance(getattr(verdict, "bias", None), str)
                or any(not isinstance(getattr(verdict, field, None), (tuple, list))
                       or any(not isinstance(item, str) for item in getattr(verdict, field))
                       for field in families)):
            return LedgerStoreReport("UNAVAILABLE", (),
                                     (f"Replay observation {position} failed validation.",))
        snapshot = {
            "replay": {
                "index": index, "close_time": close_time, "close": close,
                "trend": trend, "volatility": volatility,
                "structure_event": structure_event,
                "momentum_direction": momentum_direction,
                "data_source_id": source_id,
                "detector_versions": dict(detector_versions),
                "market_snapshot": dict(market_snapshot),
            },
            "verdict": {
                "state": verdict.state, "bias": verdict.bias,
                "supporting_families": list(verdict.supporting_families),
                "opposing_families": list(verdict.opposing_families),
                "unavailable_families": list(verdict.unavailable_families),
                "reasons": list(verdict.reasons),
                "research_only": True, "actionable": False,
            },
        }
        records.append({
            "event_id": f"{instrument}:{source_id}:{close_time}:{version_hash}",
            "occurred_at": close_time, "instrument": instrument,
            "state": verdict.state, "snapshot": snapshot,
        })
    return append_ledger_batch(path, records)
