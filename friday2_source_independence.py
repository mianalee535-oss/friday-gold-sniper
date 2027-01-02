"""Attested source-dependence audit for multi-framework observations.

Distinct framework labels are not treated as independent evidence. This module
only identifies shared inputs when a caller supplies a verified source registry;
unknown relationships remain UNKNOWN, never assumed independent.
"""
from __future__ import annotations

from collections import defaultdict


def audit_framework_source_independence(observations, source_registry):
    unavailable = {"status": "UNAVAILABLE", "groups": [], "frameworks": [],
                   "independent_source_groups": None, "research_only": True,
                   "actionable": False}
    if not isinstance(observations, list) or not isinstance(source_registry, dict):
        return {**unavailable, "reason": "Observations and source registry must be lists/mappings."}
    if len(observations) > 5000 or len(source_registry) > 5000:
        return {**unavailable, "reason": "Source audit input exceeds configured bounds."}
    groups = defaultdict(set)
    framework_sources = defaultdict(set)
    unknown = set()
    seen = set()
    for item in observations:
        if not isinstance(item, dict):
            return {**unavailable, "reason": "Malformed observation record."}
        framework, observation_id, source_id = (
            item.get("framework"), item.get("observation_id"), item.get("source_id"))
        if (not isinstance(framework, str) or not framework
                or not isinstance(observation_id, str) or not observation_id
                or observation_id in seen or not isinstance(source_id, str) or not source_id):
            return {**unavailable, "reason": "Observation identity is invalid or duplicated."}
        seen.add(observation_id)
        registry = source_registry.get(source_id)
        if (not isinstance(registry, dict) or registry.get("source_status") != "VERIFIED"
                or not isinstance(registry.get("source_family"), str)
                or not registry["source_family"].strip()
                or not isinstance(registry.get("input_ids"), list)
                or not registry["input_ids"]):
            unknown.add(framework)
            continue
        inputs = registry["input_ids"]
        if any(not isinstance(value, str) or not value.strip() for value in inputs):
            return {**unavailable, "reason": "Source registry input IDs are malformed."}
        if len(set(inputs)) != len(inputs):
            return {**unavailable, "reason": "Source registry contains duplicate input IDs."}
        family = registry["source_family"].strip()
        groups[family].update(inputs)
        framework_sources[framework].add(family)

    all_frameworks = sorted({item["framework"] for item in observations})
    family_to_frameworks = defaultdict(set)
    for framework, families in framework_sources.items():
        for family in families:
            family_to_frameworks[family].add(framework)
    shared = sorted(family for family, frameworks in family_to_frameworks.items()
                    if len(frameworks) > 1)
    overlap = []
    families = sorted(groups)
    for index, left in enumerate(families):
        for right in families[index + 1:]:
            common = sorted(groups[left] & groups[right])
            if common:
                overlap.append({"source_families": [left, right],
                                "shared_input_ids": common})
    connected = {family: set() for family in families}
    for item in overlap:
        left, right = item["source_families"]
        connected[left].add(right)
        connected[right].add(left)
    components = []
    unseen = set(families)
    while unseen:
        root = min(unseen)
        stack, component = [root], set()
        while stack:
            current = stack.pop()
            if current in component:
                continue
            component.add(current)
            stack.extend(connected[current] - component)
        unseen -= component
        components.append(sorted(component))
    groups_out = []
    for index, component in enumerate(components, 1):
        frameworks = sorted({framework for family in component
                             for framework in family_to_frameworks[family]})
        groups_out.append({"group_id": index, "source_families": component,
                           "frameworks": frameworks,
                           "shared_input_ids": sorted(set().union(
                               *(groups[family] for family in component)))})
    return {
        "status": "READY", "groups": groups_out,
        "frameworks": [{"framework": name,
                        "source_families": sorted(framework_sources.get(name, set())),
                        "independence_state": ("UNKNOWN" if name in unknown else
                            "SHARED_INPUTS" if any(name in item["frameworks"] for item in groups_out
                                if len(item["frameworks"]) > 1) else "NO_SHARED_INPUTS_DETECTED")}
                        for name in all_frameworks],
        "unknown_frameworks": sorted(unknown),
        "shared_source_families": shared,
        "overlap_pairs": overlap,
        "independent_source_groups": len(groups_out) if not unknown else None,
        "limitations": [
            "Source independence is assessed only from caller-attested registry metadata.",
            "NO_SHARED_INPUTS_DETECTED does not prove statistical independence.",
            "Missing or unverified source relationships remain UNKNOWN.",
            "Shared input IDs are treated as dependent even across different framework labels.",
        ],
        "research_only": True, "actionable": False,
    }
