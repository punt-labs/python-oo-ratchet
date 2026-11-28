"""Where every declared target of a goal stands, taken together."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from operator import methodcaller
from typing import TYPE_CHECKING

from .distance import TIERS, Standing

if TYPE_CHECKING:
    from collections.abc import Iterator


@dataclass(frozen=True, slots=True)
class Standings:
    """Where every declared target stands, taken together."""

    each: tuple[Standing, ...]

    @property
    def met(self) -> bool:
        """Return whether every target is met."""
        return all(s.met for s in self.each)

    @property
    def excess(self) -> int:
        """Return how many gaps are over the allowances, over every target."""
        return sum(s.excess for s in self.each)

    @property
    def exit_code(self) -> int:
        """Return 1 when any enforce-mode target is unmet, else 0."""
        return max((s.exit_code for s in self.each), default=0)

    def tier_totals(self) -> dict[int, int]:
        """Return the gap count of each tier among the gaps that remain.

        A target's allowance covers its least important gaps first: the highest
        tier number first. The gaps left are the most important ones, so the
        tier counts sum to ``excess``. Within a tier the gap key fixes the
        internal order, only to make it deterministic; it changes no reported
        number (tier counts, totals, JSON).
        """
        left = Counter(self._left())
        return {tier: left[tier] for tier in TIERS}

    def _left(self) -> Iterator[int]:
        for standing in self.each:
            yield from self._remaining(standing)

    @staticmethod
    def _remaining(standing: Standing) -> Iterator[int]:
        """Yield the tier of each gap left once the allowance is spent."""
        ranked = sorted(standing.distance.gaps, key=methodcaller("rank"))
        return (g.tier for g in ranked[: standing.excess])
