"""How far a tree is from its target: the gaps, counted by tier."""

from __future__ import annotations

from dataclasses import dataclass

from .gaps import Gap
from .goalspec import Mode, Target

TIERS = (0, 1, 2)


@dataclass(frozen=True, slots=True)
class Distance:
    """The gaps one check found in the working tree."""

    gaps: tuple[Gap, ...]

    @property
    def count(self) -> int:
        """Return how many gaps there are."""
        return len(self.gaps)

    def tier_totals(self) -> dict[int, int]:
        """Return the gap count of each tier, zero included."""
        return {tier: sum(1 for g in self.gaps if g.tier == tier) for tier in TIERS}


@dataclass(frozen=True, slots=True)
class Standing:
    """Where one target stands: its declaration and the distance measured."""

    check: str
    target: Target
    distance: Distance

    @property
    def met(self) -> bool:
        """Return whether the gap count is within what the target allows."""
        return self.distance.count <= self.target.allow

    @property
    def excess(self) -> int:
        """Return how many gaps are over the allowance."""
        return max(0, self.distance.count - self.target.allow)

    @property
    def exit_code(self) -> int:
        """Return 1 when an enforce-mode target is unmet, else 0."""
        return 1 if self.target.mode is Mode.ENFORCE and not self.met else 0


@dataclass(frozen=True, slots=True)
class Standings:
    """Where every declared target stands, taken together."""

    each: tuple[Standing, ...]

    @property
    def met(self) -> bool:
        """Return whether every target is met."""
        return all(s.met for s in self.each)

    @property
    def count(self) -> int:
        """Return how many gaps there are, over every target."""
        return sum(s.distance.count for s in self.each)

    @property
    def exit_code(self) -> int:
        """Return 1 when any enforce-mode target is unmet, else 0."""
        return max((s.exit_code for s in self.each), default=0)

    def tier_totals(self) -> dict[int, int]:
        """Return the gap count of each tier over every target."""
        return {
            tier: sum(s.distance.tier_totals()[tier] for s in self.each)
            for tier in TIERS
        }
