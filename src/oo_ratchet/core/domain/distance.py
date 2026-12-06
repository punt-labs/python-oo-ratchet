"""How far a tree is from its target: the gaps, counted by tier."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from .gaps import Gap
from .goalspec import Target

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

    def improves(self, before: Distance, trade_cap: int) -> bool:
        """Return whether this distance is an improvement on ``before``.

        Work from the large structure down: the first tier whose total changed
        must have gone down. The gaps this distance added at lower tiers than
        that one (new keys, repeats counted) may not exceed ``trade_cap``. When
        no tier's total changed, it is not an improvement.
        """
        moved = self._first_change(before)
        if moved is None or self.tier_totals()[moved] > before.tier_totals()[moved]:
            return False
        return self._added_below(before, moved) <= trade_cap

    def _first_change(self, before: Distance) -> int | None:
        now, was = self.tier_totals(), before.tier_totals()
        return next((t for t in TIERS if now[t] != was[t]), None)

    def _added_below(self, before: Distance, tier: int) -> int:
        """Return how many new gaps sit at a lower priority than ``tier``."""
        added = self._keyed() - before._keyed()
        return sum(n for (_, t), n in added.items() if t > tier)

    def _keyed(self) -> Counter[tuple[tuple[str, str, str, str], int]]:
        return Counter((g.key, g.tier) for g in self.gaps)


@dataclass(frozen=True, slots=True)
class Standing:
    """Where one target stands: its declaration and the distance measured."""

    check: str
    target: Target
    distance: Distance
    rings: Mapping[str, str] = field(default_factory=dict[str, str], compare=False)
    modules: frozenset[str] = field(default_factory=frozenset[str], compare=False)
    layers: frozenset[str] | None = field(default=None, compare=False)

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
        return 1 if self.target.mode.enforces and not self.met else 0
