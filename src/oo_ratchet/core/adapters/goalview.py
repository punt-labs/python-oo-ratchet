"""Render where a goal stands as the text an agent reads as its prompt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.distance import TIERS
from oo_ratchet.core.domain.goalspec import Mode

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing

GOAL = (
    "Goal: bring this Python package to the target declared in the\n"
    '[tool.oo-ratchet.goal] tables of pyproject.toml. A "gap" is one problem a\n'
    "check found. The target says how many gaps each check may have."
)


class GoalView:
    """The goal text for the declared targets: how far off, or that all are met."""

    _standings: tuple[Standing, ...]

    def __new__(cls, standings: tuple[Standing, ...]) -> Self:
        self = super().__new__(cls)
        self._standings = standings
        return self

    def lines(self) -> list[str]:
        """Return the report lines."""
        if all(s.met for s in self._standings):
            return [self._met(s) for s in self._standings]
        count = sum(s.distance.count for s in self._standings)
        noun = "gap remains" if count == 1 else "gaps remain"
        return [
            *GOAL.splitlines(),
            "",
            f"Where you are: the goal is NOT MET. {count} {noun} ({self._tiers()}).",
            *(self._unmet(s) for s in self._standings),
        ]

    def _tiers(self) -> str:
        totals = {t: 0 for t in TIERS}
        for s in self._standings:
            for tier, n in s.distance.tier_totals().items():
                totals[tier] += n
        return ", ".join(f"tier {t}: {n}" for t, n in totals.items())

    @staticmethod
    def _met(s: Standing) -> str:
        met = f"The goal is met: the {s.check} check has "
        return met + f"{s.distance.count} gaps, {s.target.allow} allowed."

    @staticmethod
    def _unmet(s: Standing) -> str:
        stance = "enforced" if s.target.mode is Mode.ENFORCE else "advisory"
        return (
            f"The {s.check} check has {s.distance.count} "
            f"({s.target.allow} allowed); it is {stance}."
        )
