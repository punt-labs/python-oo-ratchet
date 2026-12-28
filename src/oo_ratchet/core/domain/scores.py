"""A file's measured metrics and the baseline row that records them."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Self

from .errors import IncompleteScanError

Rows = dict[str, dict[str, float]]


@dataclass(frozen=True, slots=True)
class Score:
    """One file's measured metrics, as a gate's scorer reports them."""

    path: str
    metrics: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class BaselineRow:
    """One file's recorded metrics, as a baseline stores them."""

    path: str
    metrics: Mapping[str, float]

    @classmethod
    def of(cls, score: Score) -> Self:
        """Return the row that records ``score``."""
        return cls(score.path, dict(score.metrics))


@dataclass(frozen=True, slots=True)
class Measurement:
    """Everything a scan of the tree found: scores and unparseable files.

    ``outside``, in a scan of a base commit, names the files that were not in
    the source selection there: a rename brought them into it.
    """

    scores: tuple[Score, ...]
    parse_errors: frozenset[str] = frozenset()
    outside: frozenset[str] = frozenset()

    @property
    def paths(self) -> frozenset[str]:
        """Return the scored (parse-clean) paths."""
        return frozenset(score.path for score in self.scores)

    def complete(self) -> Self:
        """Return this scan, or raise if any module in it did not parse.

        A module that did not parse was not measured, wherever it is: a
        ratchet that judged only the rest could pass unmeasured code.
        """
        if self.parse_errors:
            names = ", ".join(sorted(self.parse_errors))
            raise IncompleteScanError(f"{names} could not be parsed")
        return self

    def metrics(self) -> dict[str, dict[str, float]]:
        """Return the scores as path to metric values."""
        return {score.path: dict(score.metrics) for score in self.scores}


@dataclass(frozen=True, slots=True, eq=False)
class CompletedRow(Mapping[str, float]):
    """A baseline row, what it was written without filled from the base tree.

    ``absent`` names the metrics it still lacks because that tree does not
    have the file; only their targets can judge them.
    """

    scores: Mapping[str, float]
    absent: frozenset[str] = frozenset()

    def __getitem__(self, metric: str) -> float:
        return self.scores[metric]

    def __iter__(self) -> Iterator[str]:
        return iter(self.scores)

    def __len__(self) -> int:
        return len(self.scores)
