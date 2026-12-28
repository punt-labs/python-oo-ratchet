"""Which commits changed each file, and how often files changed together."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class Tally:
    """Of the commits that touched any of some files, how many touched all."""

    together: int
    either: int

    @property
    def share(self) -> float:
        """Return the share of those commits that touched every file."""
        return self.together / self.either if self.either else 0.0

    def __str__(self) -> str:
        return f"changed together in {self.together} of {self.either} commits"


def _no_commits() -> dict[Path, frozenset[str]]:
    return {}


@dataclass(frozen=True, slots=True)
class CoChanges:
    """The commits that touched each file. Empty when history is no evidence."""

    commits: Mapping[Path, frozenset[str]] = field(default_factory=_no_commits)

    def of(self, path: Path) -> frozenset[str]:
        """Return the commits that touched ``path``."""
        return self.commits.get(path, frozenset[str]())

    def between(self, first: Path, second: Path) -> Tally | None:
        """Return the tally of two files, None unless history holds both."""
        if not (self.of(first) and self.of(second)):
            return None
        return self.tally((first, second))

    def tally(self, paths: Iterable[Path]) -> Tally:
        """Return how many commits touched all of ``paths``, and how many any."""
        held = [self.of(path) for path in paths]
        if not held:
            return Tally(0, 0)
        first, *rest = held
        return Tally(len(first.intersection(*rest)), len(first.union(*rest)))
