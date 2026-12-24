"""External data consumers and parameter-centric behavior placement."""

from __future__ import annotations

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.function_shape import FunctionShape
from oo_ratchet.core.domain.project_types import ProjectTypes

from .data_fields import DataFields
from .receiver_types import known_receivers


def envy_findings(
    declarations: list[Declaration], types: ProjectTypes
) -> list[Finding]:
    """Apply D1 and D2 to explicitly typed receivers, never inferred aliases.

    Check the functions and classes among ``declarations``; ``types`` resolves
    the annotated receivers of each function. Report envied classes once and
    feature envy once per function.
    """
    envied: dict[tuple[str, str], Finding] = {}
    out: list[Finding] = []
    for owner in declarations:
        if owner.kind == "class" or not owner.eligible:
            continue
        known = known_receivers(owner, types)
        for target in _envied(owner, known):
            envied[target.module.key, target.symbol] = target.finding(
                Rules.ENVIED_DATA, "two or more fields read in another module"
            )
        out.extend(_feature(owner, known))
    return list(envied.values()) + out


def _envied(owner: Declaration, known: dict[str, Declaration]) -> list[Declaration]:
    reads = FunctionShape(owner).reads()
    return [
        target
        for name, target in known.items()
        if target.module.key != owner.module.key
        and target.eligible
        and DataFields(target).data_only()
        and len(reads.get(name, set()) & DataFields(target).names()) >= 2
    ]


def _envied_parameters(
    owner: Declaration, shape: FunctionShape, known: dict[str, Declaration]
) -> list[str]:
    """Name concrete-class parameters whose attributes dominate the body."""
    reads = shape.reads()
    own = len(reads.get("self", set())) if owner.kind == "method" else 0
    parameters = {a.arg for a in shape.parameters()} - {"self", "cls"}
    return sorted(
        name
        for name in parameters & known.keys()
        if len(reads.get(name, set())) >= 3
        and len(reads[name]) > own
        and not DataFields(known[name]).interface()
    )


def _feature(owner: Declaration, known: dict[str, Declaration]) -> list[Finding]:
    shape = FunctionShape(owner)
    if shape.decoder():
        return []
    candidates = _envied_parameters(owner, shape, known)
    return (
        [
            owner.finding(
                Rules.FEATURE_ENVY,
                "parameter attributes dominate: " + ", ".join(candidates),
            )
        ]
        if candidates
        else []
    )
