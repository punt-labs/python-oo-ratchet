"""Forwarding and method-connectivity findings on class declarations."""

from __future__ import annotations

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.project_types import ProjectTypes

from .method_graph import method_components
from .middle_man import MiddleMan


def class_shape_findings(
    declarations: list[Declaration], types: ProjectTypes
) -> list[Finding]:
    """Return class-keyed D7 and D8 findings for the classes among ``declarations``.

    ``types`` resolves the Protocol bases that exempt a class from the
    middle-man rule. The findings are independent of the data-placement
    layer exclusions.
    """
    findings: list[Finding] = []
    for owner in declarations:
        if owner.kind != "class":
            continue
        if MiddleMan(owner, types).found():
            findings.append(
                owner.finding(
                    Rules.MIDDLE_MAN,
                    "public methods only forward to one collaborator",
                )
            )
        components = method_components(owner)
        if components > 1:
            findings.append(owner.finding(Rules.SPLIT_COHESION, f"LCOM4={components}"))
    return findings
