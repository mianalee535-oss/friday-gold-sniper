"""Adapters from verified A.U.R.A./Radar framework reports to evidence records.

Adapters require caller-attested source metadata and preserve OHLC-only
limitations. Unsupported event types or missing provenance fail closed.
"""
from __future__ import annotations

from collections.abc import Mapping

FRAMEWORKS = {"AUCTION", "WYCKOFF", "STRUCTURE", "VOLATILITY", "LIQUIDITY"}
DIRECTIONS = {"BULLISH", "BEARISH", "NEUTRAL", "UNRESOLVED"}

_WYCKOFF = {
    "SPRING_HYPOTHESIS": "BULLISH",
    "SIGN_OF_STRENGTH_HYPOTHESIS": "BULLISH",
    "UPTHRUST_HYPOTHESIS": "BEARISH",
    "SIGN_OF_WEAKNESS_HYPOTHESIS": "BEARISH",
}
_STRUCTURE = {
    "UPSWEEP_RECLAIM": "BEARISH",
    "DOWNSWEEP_RECLAIM": "BULLISH",
    "RANGE_BREAK_UP": "BULLISH",
    "RANGE_BREAK_DOWN": "BEARISH",
}


def _get(value, key, default=None):
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


def _timestamp(value):
    from datetime import datetime
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.tzinfo is not None and parsed.utcoffset() is not None
    except (ValueError, OverflowError):
        return False


def _direction(value):
    if value in ("BULLISH", "BEARISH", "NEUTRAL", "UNRESOLVED"):
        return value
    return None


def adapt_framework_reports(reports, metadata, bars_by_framework=None):
    """Convert verified framework reports into normalized evidence records.

    metadata[FRAMEWORK] must contain source_status='VERIFIED', source_id,
    provenance and timeframe. AUCTION/VOLATILITY require observed_at; event
    frameworks derive timestamps from their indexed closed-candle archive.
    """
    unavailable = {"status": "UNAVAILABLE", "observations": [],
                   "research_only": True, "actionable": False}
    if not isinstance(reports, Mapping) or not isinstance(metadata, Mapping):
        return {**unavailable, "reason": "Reports and metadata must be mappings."}
    bars_by_framework = bars_by_framework if isinstance(bars_by_framework, Mapping) else {}
    observations = []
    skipped = []
    for framework, report in reports.items():
        if not isinstance(framework, str) or framework not in FRAMEWORKS:
            return {**unavailable, "reason": "Unsupported framework name."}
        if report is None:
            continue
        meta = metadata.get(framework)
        if (not isinstance(meta, Mapping) or meta.get("source_status") != "VERIFIED"
                or not isinstance(meta.get("source_id"), str) or not meta["source_id"].strip()
                or not isinstance(meta.get("provenance"), str) or not meta["provenance"].strip()
                or not isinstance(meta.get("timeframe"), str) or not meta["timeframe"].strip()):
            return {**unavailable, "reason": framework + " source metadata is not verified."}
        state = _get(report, "state", _get(report, "status"))
        if state not in ("VERIFIED", "SCANNED"):
            skipped.append(framework)
            continue
        source_id = meta["source_id"]
        provenance = meta["provenance"]
        timeframe = meta["timeframe"]

        def append(observation_id, observed_at, direction, classification):
            if (not _timestamp(observed_at) or _direction(direction) is None
                    or not isinstance(classification, str) or not classification.strip()):
                raise ValueError(framework + " observation is malformed.")
            observations.append({
                "framework": framework, "observation_id": observation_id,
                "observed_at": observed_at, "direction": direction,
                "classification": classification, "source_id": source_id,
                "provenance": provenance, "timeframe": timeframe,
            })

        try:
            if framework in {"AUCTION", "VOLATILITY"}:
                observed_at = meta.get("observed_at")
                direction = _get(report, "direction")
                classification = (_get(report, "classification") if framework == "AUCTION"
                                  else _get(report, "regime"))
                if framework == "AUCTION" and _get(report, "source_id") != source_id:
                    raise ValueError("Auction report source does not match attested metadata.")
                append(framework.lower() + ":" + source_id, observed_at,
                       direction, classification)
            elif framework in {"WYCKOFF", "STRUCTURE"}:
                bars = bars_by_framework.get(framework)
                events = _get(report, "events", ())
                if not isinstance(events, (list, tuple)):
                    raise ValueError(framework + " events must be a sequence.")
                mapping = _WYCKOFF if framework == "WYCKOFF" else _STRUCTURE
                for index, event in enumerate(events):
                    bar_index = _get(event, "index")
                    event_name = _get(event, "event")
                    if (isinstance(bar_index, bool) or not isinstance(bar_index, int)
                            or not isinstance(bars, (list, tuple))
                            or bar_index < 0 or bar_index >= len(bars)
                            or event_name not in mapping):
                        raise ValueError(framework + " event index/type cannot be verified.")
                    bar = bars[bar_index]
                    observed_at = _get(bar, "close_time")
                    append(framework.lower() + ":" + source_id + ":" + str(index),
                           observed_at, mapping[event_name], event_name)
            else:
                events = _get(report, "events", ())
                if not isinstance(events, (list, tuple)):
                    raise ValueError("LIQUIDITY events must be a sequence.")
                for index, event in enumerate(events):
                    event_name = _get(event, "event_type")
                    observed_at = _get(event, "time")
                    evidence = _get(event, "evidence", {})
                    raw_direction = _get(event, "directional_hypothesis")
                    if raw_direction is None:
                        raw_direction = _get(evidence, "direction", "UNRESOLVED")
                    direction = {"UP": "BULLISH", "DOWN": "BEARISH",
                                 "FLAT": "NEUTRAL"}.get(raw_direction, raw_direction)
                    if not isinstance(event_name, str) or not event_name.strip():
                        raise ValueError("LIQUIDITY event type is missing.")
                    append("liquidity:" + source_id + ":" + str(index),
                           observed_at, direction, event_name)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
            return {**unavailable, "reason": str(exc)}

    return {
        "status": "READY", "observations": observations,
        "frameworks_adapted": sorted({item["framework"] for item in observations}),
        "frameworks_skipped_unavailable": sorted(skipped),
        "limitations": [
            "Only verified reports with caller-attested source metadata are adapted.",
            "Wyckoff and structure event timestamps come from the indexed supplied closed-candle archive.",
            "Frameworks may share underlying OHLC data; adapter output is not independent statistical confirmation.",
            "Missing or unsupported evidence is not replaced with an inferred observation.",
        ],
        "research_only": True, "actionable": False,
    }
