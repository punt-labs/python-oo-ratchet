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


_Entries = list[tuple[Declaration, frozenset[str], tuple[str, str]]]


def _reported(
    entries: _Entries, names: frozenset[str], support: tuple[int, ...]
) -> list[Finding]:
    """Return the findings of one shared name set over its ``support``."""
    held = _held(entries, names, support)
    told = "".join(f"; {name} holds them" for name in held.values())
    detail = ", ".join(sorted(names)) + told
    return [
        entries[i][0].finding(Rules.DATA_CLUMP, detail)
        for i in support
        if i not in held
    ]


def _held(
    entries: _Entries, names: frozenset[str], support: tuple[int, ...]
) -> dict[int, str]:
    """Return the one owner of ``support`` whose class holds ``names``.

    An owner stands for its class family. The class holds the names when any
    declaration of the family has exactly them and is the class or one of its
    constructors. With no such family, or several that repeat each other,
    nothing is held.
    """
    held = {i: _holder(entries, names, entries[i][2]) for i in support}
    held = {i: name for i, name in held.items() if name}
    return held if len(held) == 1 else {}


def _holder(entries: _Entries, names: frozenset[str], family: tuple[str, str]) -> str:
    """Return the class of ``family`` when it holds exactly ``names``, else "".

    The class holds them as its fields, or as the parameters of its
    ``__init__`` or ``__new__``, which may keep them in private fields. A
    family with no class (a function) holds nothing.
    """
    exact = [d for d, found, key in entries if key == family and found == names]
    constructors = {f"{family[1]}.__init__", f"{family[1]}.__new__"}
    holds = any(
        d.symbol == family[1] if d.kind == "class" else d.symbol in constructors
        for d in exact
    )
    return family[1] if holds else ""


def _families(keys: list[tuple[str, str]]) -> list[int]:
    """Return the number of each key: distinct keys count up by first appearance."""
    indices: dict[tuple[str, str], int] = {}
    for key in keys:
        if key not in indices:
            indices[key] = len(indices)
    return [indices[key] for key in keys]
