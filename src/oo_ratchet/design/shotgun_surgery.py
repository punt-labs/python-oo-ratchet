"""Sets of files that most commits change together: Shotgun Surgery."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.findings import Finding, Rules

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from oo_ratchet.core.domain.cochange import CoChanges
    from oo_ratchet.core.domain.modules import Module

__all__ = ["shotgun_findings"]

MIN_FILES = 3
"""Two files that change together are a pair, not a change spread about."""

MIN_TOGETHER = 4
"""Fewer shared commits than this are chance, or the files being added."""

SHARE = 0.5
"""A set must change together in more than this share of its commits."""


def shotgun_findings(modules: list[Module], history: CoChanges) -> list[Finding]:
    """Return one finding for each set of files that change together.

    A set holds ``MIN_FILES`` or more files, and more than ``SHARE`` of the
    commits that touch any of them touch all of them. A file is in one set at
    most. The sets start from the pairs that change together most.
    """
    judged = {module.path: module for module in _judged(modules)}
    partners = _partners(history, judged)
    found: list[Finding] = []
    taken: set[Path] = set()
    for first, second in _ordered(history, partners):
        if taken.isdisjoint((first, second)):
            group = _grown(history, partners, [first, second], taken)
            if len(group) >= MIN_FILES:
                taken.update(group)
                files = [judged[path] for path in sorted(group)]
                found.append(_finding(files, history))
    return found


def _judged(modules: list[Module]) -> list[Module]:
    """Return ``modules`` without state files and the tests of another of them.

    A module and its own test file are expected to change together.
    """
    names = {module.path.stem.lstrip("_") for module in modules}
    return [
        module
        for module in modules
        if ".punt-labs" not in module.path.parts
        and not _tests_one_of(module.path.stem, names)
    ]


def _tests_one_of(stem: str, names: set[str]) -> bool:
    subjects = (stem.removeprefix("test_"), stem.removesuffix("_test"))
    return any(subject != stem and subject in names for subject in subjects)


def _holds(history: CoChanges, paths: Iterable[Path]) -> bool:
    tally = history.tally(paths)
    return tally.together >= MIN_TOGETHER and tally.share > SHARE


def _partners(history: CoChanges, modules: dict[Path, Module]) -> dict[Path, set[Path]]:
    """Return, for each file, the files it changes together with as a pair."""
    touched: defaultdict[str, list[Path]] = defaultdict(list)
    for path in sorted(modules):
        for commit in history.of(path):
            touched[commit].append(path)
    shared = Counter(
        pair for paths in touched.values() for pair in combinations(paths, 2)
    )
    partners: defaultdict[Path, set[Path]] = defaultdict(set)
    for pair, count in shared.items():
        if count >= MIN_TOGETHER and _holds(history, pair):
            first, second = pair
            partners[first].add(second)
            partners[second].add(first)
    return dict(partners)


def _ordered(
    history: CoChanges, partners: dict[Path, set[Path]]
) -> list[tuple[Path, Path]]:
    """Return each pair once, those that change together most first."""
    pairs = [(a, b) for a, others in partners.items() for b in others if a < b]
    tallies = {pair: history.tally(pair) for pair in pairs}
    return sorted(pairs, key=lambda p: (-tallies[p].share, -tallies[p].together, p))


def _grown(
    history: CoChanges,
    partners: dict[Path, set[Path]],
    group: list[Path],
    taken: set[Path],
) -> list[Path]:
    """Return ``group`` with each further file the set still holds with.

    Every subset of such a set holds too, so only a partner of all its files
    can join. The one that keeps the share highest joins first.
    """
    while True:
        rest = (partners[path] for path in group[1:])
        common = partners[group[0]].intersection(*rest) - taken
        joining = [p for p in sorted(common) if _holds(history, [*group, p])]
        if not joining:
            return group
        group.append(max(joining, key=lambda p: history.tally([*group, p]).share))


def _finding(files: list[Module], history: CoChanges) -> Finding:
    """Return the finding on the set ``files``, at the first of them."""
    first, *rest = (module.key for module in files)
    others = f"{', '.join(rest[:-1])} and {rest[-1]}"
    tally = history.tally(module.path for module in files)
    site = Finding.Site(1, first)
    return files[0].finding(Rules.SHOTGUN_SURGERY, site, f"with {others}, {tally}")
