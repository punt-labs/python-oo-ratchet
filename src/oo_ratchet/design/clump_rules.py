"""Repeated syntactic class fields and function parameter bundles."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Self

from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.findings import Finding, Rules

from .clump_owners import clump_entries


class _ClumpSets:
    """Retain maximal intersections for each identical set of supporting owners."""

    _sets: list[frozenset[str]]
    _families: list[int]

    def __new__(
        cls, sets: list[frozenset[str]], families: list[int] | None = None
    ) -> Self:
        """Hold name sets and the independence family of each set.

        ``families`` defaults to one family per set.
        """
        self = super().__new__(cls)
        self._sets = sets
        self._families = list(range(len(sets))) if families is None else families
        return self

    def repeated(self) -> list[tuple[frozenset[str], tuple[int, ...]]]:
        """Return deterministic candidates of four names supported by three owners."""
        groups: dict[tuple[int, ...], list[frozenset[str]]] = {}
        for candidate in sorted(self._intersections(), key=lambda s: tuple(sorted(s))):
            owners = tuple(
                sorted(
                    {
                        self._families[i]
                        for i, names in enumerate(self._sets)
                        if candidate <= names
                    }
                )
            )
            if len(owners) >= 3:
                groups.setdefault(owners, []).append(candidate)
        return [
            (names, self._representatives(names)) for names, _ in self._maximal(groups)
        ]

    def _representatives(self, candidate: frozenset[str]) -> tuple[int, ...]:
        representatives: dict[int, int] = {}
        for i, names in enumerate(self._sets):
            if candidate <= names:
                representatives.setdefault(self._families[i], i)
        return tuple(representatives.values())

    @staticmethod
    def _maximal(
        groups: dict[tuple[int, ...], list[frozenset[str]]],
    ) -> list[tuple[frozenset[str], tuple[int, ...]]]:
        return [
            (names, owners)
            for owners, candidates in groups.items()
            for names in candidates
            if not any(names < other for other in candidates)
        ]

    def _intersections(self) -> set[frozenset[str]]:
        owners = [names for names in self._supported_sets() if len(names) >= 4]
        return {
            candidate
            for left, right in combinations(owners, 2)
            if len(candidate := left & right) >= 4
        }

    def _supported_sets(self) -> list[frozenset[str]]:
        counts = Counter(
            name
            for _, name in {
                (family, name)
                for family, names in zip(self._families, self._sets, strict=True)
                for name in names
            }
        )
        return [
            frozenset(name for name in names if counts[name] >= 3)
            for names in self._sets
        ]


def clump_findings(declarations: list[Declaration]) -> list[Finding]:
    """Report each owner of a maximal shared name set, with no type inference.

    Read ``declarations`` and attach sorted shared names to each of their
    eligible owners. One class whose fields are exactly the shared names holds
    them together: it is left out, and the other owners are told its name.
    """
    entries = clump_entries(declarations)
    sets = [names for _, names, _ in entries]
    families = _families([key for _, _, key in entries])
    return [
        finding
        for names, support in _ClumpSets(sets, families).repeated()
        for finding in _reported(entries, names, support)
    ]


def _reported(
    entries: list[tuple[Declaration, frozenset[str], tuple[str, str]]],
    names: frozenset[str],
    support: tuple[int, ...],
) -> list[Finding]:
    """Return the findings of one shared name set over its ``support``."""
    holders = [i for i in support if _holds(entries[i][0], entries[i][1], names)]
    detail = ", ".join(sorted(names))
    if len(holders) != 1:
        return [entries[i][0].finding(Rules.DATA_CLUMP, detail) for i in support]
    detail += f"; {entries[holders[0]][0].symbol} holds them"
    return [
        entries[i][0].finding(Rules.DATA_CLUMP, detail)
        for i in support
        if i != holders[0]
    ]


def _holds(owner: Declaration, fields: frozenset[str], names: frozenset[str]) -> bool:
    """Return whether ``owner`` is a class whose ``fields`` are exactly ``names``."""
    return owner.kind == "class" and fields == names


def _families(keys: list[tuple[str, str]]) -> list[int]:
    """Return the number of each key: distinct keys count up by first appearance."""
    indices: dict[tuple[str, str], int] = {}
    for key in keys:
        if key not in indices:
            indices[key] = len(indices)
    return [indices[key] for key in keys]
