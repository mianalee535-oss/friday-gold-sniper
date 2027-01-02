"""Record AURA research verdicts in the durable hash-chained ledger."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from aura_ledger import ALLOWED_STATES
from aura_ledger_store import LedgerStoreReport, append_ledger_file


def _record_research_verdict(path, verdict: Any, *, event_id: str,
                           occurred_at: str, instrument: str,
                           detector_versions: Mapping,
                           market_snapshot: Mapping) -> LedgerStoreReport:
    """Persist one non-actionable AURA verdict with its supplied provenance."""
    if getattr(verdict, "research_only", None) is not True:
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Only explicitly research-only verdicts may be recorded.",))
    if getattr(verdict, "actionable", None) is not False:
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Actionable or unspecified verdicts are forbidden.",))
    state = getattr(verdict, "state", None)
    if not isinstance(state, str) or state not in ALLOWED_STATES:
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Verdict state is not an allowed research state.",))
    bias = getattr(verdict, "bias", None)
    fields = ("supporting_families", "opposing_families",
              "unavailable_families", "reasons")
    if not isinstance(bias, str) or any(
            not isinstance(getattr(verdict, field, None), (tuple, list))
            or any(not isinstance(item, str) for item in getattr(verdict, field))
            for field in fields):
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Verdict explanation fields are malformed.",))
    if not isinstance(detector_versions, Mapping) or not isinstance(market_snapshot, Mapping):
        return LedgerStoreReport("UNAVAILABLE", (),
                                 ("Detector versions and market snapshot must be mappings.",))
    snapshot = {
        "verdict": {
            "state": state,
            "bias": bias,
            "supporting_families": list(verdict.supporting_families),
            "opposing_families": list(verdict.opposing_families),
            "unavailable_families": list(verdict.unavailable_families),
            "reasons": list(verdict.reasons),
            "research_only": True,
            "actionable": False,
        },
        "detector_versions": dict(detector_versions),
        "market_snapshot": dict(market_snapshot),
    }
    return append_ledger_file(
        path, event_id=event_id, occurred_at=occurred_at,
        instrument=instrument, state=state, snapshot=snapshot)



def record_research_verdict(path, verdict: Any, *, event_id: str,
                            occurred_at: str, instrument: str,
                            detector_versions: Mapping,
                            market_snapshot: Mapping) -> LedgerStoreReport:
    """Record a verdict, converting hostile or broken inputs to UNAVAILABLE."""
    try:
        return _record_research_verdict(
            path, verdict, event_id=event_id, occurred_at=occurred_at,
            instrument=instrument, detector_versions=detector_versions,
            market_snapshot=market_snapshot)
    except Exception:
        return LedgerStoreReport(
            "UNAVAILABLE", (),
            ("Verdict or provenance metadata could not be read safely.",))
