"""Which commits changed each file, and how often files changed together."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Tally:
    """Of the commits that touched any of some files, how many touched all."""

    together: int
    either: int

    def __str__(self) -> str:
        return f"changed together in {self.together} of {self.either} commits"


@dataclass(frozen=True, slots=True)
class CoChanges:
    """The commits that touched each file. Empty when history is no evidence."""

    commits: Mapping[Path, frozenset[str]] = field(default_factory=dict)

    def of(self, path: Path) -> frozenset[str]:
        """Return the commits that touched ``path``."""
        return self.commits.get(path, frozenset())

    def tally(self, paths: Iterable[Path]) -> Tally:
        """Return how many commits touched all of ``paths``, and how many any."""
        held = [self.of(path) for path in paths]
        if not held:
            return Tally(0, 0)
        return Tally(len(frozenset.intersection(*held)), len(frozenset.union(*held)))
