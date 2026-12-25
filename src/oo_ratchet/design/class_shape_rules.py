"""Forwarding, method-connectivity and near-copy findings on classes."""

from __future__ import annotations

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.modules import Module
from oo_ratchet.core.domain.project_types import ProjectTypes

from .method_graph import method_components
from .middle_man import MiddleMan
from .near_copy_rules import near_copy_findings
from .temporary_field import temporary_field_findings


def class_shape_findings(
    declarations: list[Declaration], types: ProjectTypes, modules: list[Module]
) -> list[Finding]:
    """Return the D7, D8, near-copy and temporary-field findings on classes.

    The classes are those in ``declarations``. ``types`` resolves the
    Protocol bases that exempt a class from the middle-man rule, and
    ``modules`` are the scanned tree, where a temporary field is named
    nowhere but in its class. The findings are independent of the
    data-placement layer exclusions.
    """
    findings = near_copy_findings(declarations)
    findings.extend(temporary_field_findings(declarations, modules))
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
