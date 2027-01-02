"""A.U.R.A. independent evidence-reasoning core.

AURA is intentionally separate from the existing F.R.I.D.A.Y. Radar.
It arbitrates detector findings; it does not import or reuse that radar.
This first slice creates research verdicts only, never broker instructions.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import islice
from typing import Iterable


ALLOWED_DIRECTIONS = {"BULLISH", "BEARISH", "NEUTRAL"}
ALLOWED_FINDING_STATUS = {"OBSERVED", "VERIFIED", "UNAVAILABLE"}
CRITICAL_GATES = ("market_data", "session", "news", "execution")


@dataclass(frozen=True)
class Finding:
    family: str
    direction: str
    status: str
    evidence: tuple[str, ...]
    source_id: str


@dataclass(frozen=True)
class AURAVerdict:
    state: str
    bias: str
    supporting_families: tuple[str, ...]
    opposing_families: tuple[str, ...]
    unavailable_families: tuple[str, ...]
    reasons: tuple[str, ...]
    research_only: bool = True
    actionable: bool = False


def _normalise_finding(item):
    if isinstance(item, Finding):
        raw = item
    elif isinstance(item, dict):
        evidence = item.get("evidence", ())
        if not isinstance(evidence, (tuple, list)):
            return None
        raw = Finding(
            family=item.get("family"),
            direction=item.get("direction"),
            status=item.get("status"),
            evidence=tuple(evidence),
            source_id=item.get("source_id"),
        )
    else:
        return None
    if (not isinstance(raw.family, str) or not raw.family.strip()
            or not isinstance(raw.direction, str)
            or raw.direction not in ALLOWED_DIRECTIONS
            or not isinstance(raw.status, str)
            or raw.status not in ALLOWED_FINDING_STATUS
            or not isinstance(raw.source_id, str) or not raw.source_id.strip()
            or not isinstance(raw.evidence, tuple)
            or not raw.evidence
            or any(not isinstance(x, str) or not x.strip() for x in raw.evidence)):
        return None
    return raw


def reason_over_market(findings: Iterable, gates: dict,
                       min_independent_families: int = 2,
                       max_findings: int = 500) -> AURAVerdict:
    """Arbitrate independent detector findings without inventing probability.

    Families, not raw detector count, define independence. Unavailable critical
    gates block actionability but do not erase a research-only hypothesis.
    Conflicting directional evidence returns CONFLICT / NO_TRADE.
    """
    if (isinstance(min_independent_families, bool)
            or not isinstance(min_independent_families, int)
            or min_independent_families < 2):
        raise ValueError("min_independent_families must be an integer >= 2")
    if (isinstance(max_findings, bool) or not isinstance(max_findings, int)
            or max_findings < 1):
        return AURAVerdict("UNAVAILABLE", "UNRESOLVED", (), (), (),
                           ("Finding limit must be a positive integer.",))
    if not isinstance(gates, dict):
        return AURAVerdict("UNAVAILABLE", "UNRESOLVED", (), (), (),
                           ("Gate evidence is malformed.",))
    try:
        supplied = list(islice(iter(findings), max_findings + 1))
        if len(supplied) > max_findings:
            return AURAVerdict("UNAVAILABLE", "UNRESOLVED", (), (), (),
                               (f"Finding collection exceeds the {max_findings}-finding limit.",))
        normalised = [_normalise_finding(x) for x in supplied]
    except Exception:
        return AURAVerdict("UNAVAILABLE", "UNRESOLVED", (), (), (),
                           ("Detector findings could not be read safely.",))
    if any(x is None for x in normalised):
        return AURAVerdict("UNAVAILABLE", "UNRESOLVED", (), (), (),
                           ("One or more detector findings are malformed.",))
    if not normalised:
        return AURAVerdict("NO_TRADE", "UNRESOLVED", (), (), (),
                           ("No detector evidence supplied.",))

    unavailable = tuple(sorted({x.family for x in normalised
                                if x.status == "UNAVAILABLE"}))
    verified = [x for x in normalised if x.status == "VERIFIED"]
    observed = [x for x in normalised if x.status == "OBSERVED"]
    bullish = {x.family for x in verified if x.direction == "BULLISH"}
    bearish = {x.family for x in verified if x.direction == "BEARISH"}
    if bullish and bearish:
        return AURAVerdict(
            "CONFLICT", "UNRESOLVED", tuple(sorted(bullish)),
            tuple(sorted(bearish)), unavailable,
            ("Independent verified families disagree; AURA will not force a direction.",))

    direction = "BULLISH" if bullish else "BEARISH" if bearish else "UNRESOLVED"
    supporting = bullish if direction == "BULLISH" else bearish
    supporting_sources = {x.source_id for x in verified
                          if x.direction == direction and x.family in supporting}
    if (len(supporting) < min_independent_families
            or len(supporting_sources) < min_independent_families):
        return AURAVerdict(
            "NO_TRADE", direction, tuple(sorted(supporting)), (),
            unavailable,
            ("Insufficient independent verified detector families or evidence origins.",
             "Findings sharing one source_id cannot be counted as independent confirmation.",
             "Observed-only findings cannot independently authorize a directional candidate."))

    gate_failures = tuple(
        name for name in CRITICAL_GATES
        if gates.get(name) != "VERIFIED"
    )
    reasons = ["Directional hypothesis supported by independent verified families."]
    if observed:
        reasons.append("Observed-only findings are displayed but do not count as verified support.")
    if unavailable:
        reasons.append("Some detector families are unavailable.")
    if gate_failures:
        reasons.append("Critical gates not verified: " + ", ".join(
            f"{name}={gates.get(name, 'UNAVAILABLE')}" for name in gate_failures) + ".")
        return AURAVerdict("RESEARCH_CANDIDATE", direction,
                           tuple(sorted(supporting)), (), unavailable, tuple(reasons))
    # Even complete gates do not make this first reasoning slice actionable:
    # execution policy, calibration and human-approved release are separate.
    reasons.append("AURA core is research-only; execution and release authorization are not implemented.")
    return AURAVerdict("RESEARCH_CANDIDATE", direction,
                       tuple(sorted(supporting)), (), unavailable, tuple(reasons))
