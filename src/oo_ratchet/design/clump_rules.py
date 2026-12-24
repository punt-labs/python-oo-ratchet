"""Repeated syntactic class fields and function parameter bundles."""

from __future__ import annotations

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules

from .clump_owners import clump_entries
from .clump_sets import ClumpSets


def clump_findings(declarations: list[Declaration]) -> list[Finding]:
    """Report each owner of a maximal shared name set, with no type inference.

    Read ``declarations`` and attach sorted shared names to
    each of their eligible owners.
    """
    entries = clump_entries(declarations)
    sets = [names for _, names, _ in entries]
    families = _families([key for _, _, key in entries])
    return [
        entries[i][0].finding(Rules.DATA_CLUMP, ", ".join(sorted(names)))
        for names, support in ClumpSets(sets, families).repeated()
        for i in support
    ]


def _families(keys: list[tuple[str, str]]) -> list[int]:
    """Return the number of each key: distinct keys count up by first appearance."""
    indices: dict[tuple[str, str], int] = {}
    for key in keys:
        if key not in indices:
            indices[key] = len(indices)
    return [indices[key] for key in keys]
