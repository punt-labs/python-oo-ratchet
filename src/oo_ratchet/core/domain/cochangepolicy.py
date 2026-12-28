"""Decide which commits of a log count toward files changing together."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from .cochange import CoChanges, is_test
from .commitgraph import NameTrail

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

    from .commitgraph import Commit

MAX_FILES = 30
"""A commit that touches more of the scanned files says nothing about which
belong together. Tests, documents and records do not count: a squashed pull
request carries them along."""


def co_changes(log: Iterable[Commit], wanted: Mapping[str, Path]) -> CoChanges:
    """Return which commits of ``log`` touched each of the ``wanted`` files.

    ``wanted`` gives each file by its name in the repository. A commit of more
    than ``MAX_FILES`` of them is left out, and so is a file whose history the
    branches tell in two ways.
    """
    trail = NameTrail()
    limited = frozenset(name for name in wanted if not is_test(name))
    found: defaultdict[str, set[str]] = defaultdict(set)
    for sha, touched in trail.walk(log):
        if len(touched & limited) <= MAX_FILES:
            for name in touched & wanted.keys():
                found[name].add(sha)
    uncertain = trail.uncertain & wanted.keys()
    return CoChanges.with_tests(
        {wanted[n]: frozenset(c) for n, c in found.items() if n not in uncertain},
        [wanted[name] for name in uncertain],
    )
