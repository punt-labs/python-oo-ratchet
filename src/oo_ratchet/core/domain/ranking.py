"""Which cause to fix first: a fixed, model-free order."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .causes import Cause
from .mode import Mode


@dataclass(frozen=True, slots=True)
class Ranking:
    """Causes in the order to fix them."""

    causes: tuple[Cause, ...]

    def top(self, n: int) -> tuple[Cause, ...]:
        """Return the first ``n`` causes."""
        return self.causes[:n]

    def get(self, cause_id: str) -> Cause | None:
        """Return the cause with this id, or ``None`` when no gap has it."""
        return next((c for c in self.causes if c.id == cause_id), None)


@dataclass(frozen=True, slots=True)
class Ranker:
    """Orders causes by the key of the design (Design 6), every part total.

    The key, ascending: enforced checks first, then the largest priority (how
    far over their limits its gaps are, weighted by tier), then the lowest tier
    of its worst gap, then the most gaps cleared, then the fewest modules
    touched, then the id string. The first three parts are policy; the rest
    make the order total, so equal keys cannot occur.
    """

    modes: Mapping[str, Mode]

    def rank(self, causes: tuple[Cause, ...]) -> Ranking:
        """Return ``causes`` best first."""
        return Ranking(tuple(sorted(causes, key=self.key)))

    def key(self, cause: Cause) -> tuple[bool, float, int, int, int, str]:
        """Return the sort key of one cause."""
        return cause.rank_key(enforced=self.modes.get(cause.check) is Mode.ENFORCE)
