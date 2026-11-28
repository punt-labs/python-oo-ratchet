"""Where every declared target of a goal stands, taken together."""

from __future__ import annotations

from dataclasses import dataclass

from .distance import TIERS, Standing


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
        """Return the gap count of each tier over the targets that are not met."""
        return {tier: self._unmet_in(tier) for tier in TIERS}

    def _unmet_in(self, tier: int) -> int:
        return sum(s.distance.tier_totals()[tier] for s in self.each if not s.met)
