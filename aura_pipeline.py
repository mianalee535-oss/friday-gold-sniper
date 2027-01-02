"""A.U.R.A. caller-driven research evaluation pipeline.

This orchestration layer accepts precomputed evidence and validated gate
reports. It does not fetch market data, scan continuously, place trades, or
produce actionable instructions.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from aura_gate_adapter import assemble_gate_statuses
from aura_ledger import canonical_event_id
from aura_reasoning import AURAVerdict, reason_over_market
from aura_research_recorder import record_research_verdict


@dataclass(frozen=True)
class AURAPipelineReport:
    verdict: AURAVerdict
    gates: tuple[tuple[str, str], ...]
    ledger_state: str
    ledger_issues: tuple[str, ...] = ()
    ledger_durable: bool = True
    research_only: bool = True
    actionable: bool = False


def evaluate_research_cycle(*, findings: Iterable,
                            market_data_report: Any,
                            session_report: Any,
                            news_report: Any,
                            instrument: str,
                            occurred_at: str,
                            detector_versions: Mapping,
                            market_snapshot: Mapping,
                            ledger_path=None,
                            execution_state: str = "UNAVAILABLE",
                            min_independent_families: int = 2) -> AURAPipelineReport:
    """Evaluate one supplied snapshot and optionally record its research verdict."""
    gates = assemble_gate_statuses(
        market_data_report, session_report, news_report,
        execution_state=execution_state)
    try:
        event_id = canonical_event_id(instrument, occurred_at)
    except (TypeError, ValueError, OverflowError):
        verdict = AURAVerdict(
            "UNAVAILABLE", "UNRESOLVED", (), (), (),
            ("Cycle instrument or timestamp is invalid; evaluation refused.",))
        return AURAPipelineReport(
            verdict, tuple(sorted(gates.items())), "NOT_ATTEMPTED",
            ("Cycle identity validation failed.",))
    verdict = reason_over_market(
        findings, gates, min_independent_families=min_independent_families)
    if ledger_path is None:
        return AURAPipelineReport(
            verdict, tuple(sorted(gates.items())), "NOT_CONFIGURED")
    recorded = record_research_verdict(
        ledger_path, verdict, event_id=event_id,
        occurred_at=occurred_at, instrument=instrument,
        detector_versions=detector_versions, market_snapshot=market_snapshot)
    return AURAPipelineReport(
        verdict, tuple(sorted(gates.items())), recorded.state,
        recorded.issues, ledger_durable=recorded.durable,
        research_only=True, actionable=False)
