"""Render where a goal stands as the text an agent reads as its prompt."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing
    from oo_ratchet.core.domain.standings import Standings

GOAL = (
    "Goal: bring this Python package to the target declared in the\n"
    '[tool.oo-ratchet.goal] tables of pyproject.toml. A "gap" is one problem a\n'
    "check found. The target says how many gaps each check may have.\n"
    "\n"
    "Fixes are listed by priority, largest first, enforced checks before\n"
    "advisory ones. Priority is a problem's size times the weight of its tier.\n"
    "Size is how far over its limit it is, as a share of the limit (18 against\n"
    "a limit of 5 is 2.6). File measures, oversized code and entry functions\n"
    "are sized so. A class in the wrong place or too visible has the share of\n"
    "it that is not work, near 1 for a tiny class. Every other finding has\n"
    "size 1. The small classes of one package are one problem, and their sizes\n"
    "add up. The tiers are: tier 0 (weight 4), a forbidden import between\n"
    "layers or an oversized module, class or function; tier 1 (weight 2), a\n"
    "design problem in a class; tier 2 (weight 1), a measure of one file."
)


class GoalView:
    """The goal text for the declared targets: how far off, or that it is met."""

    _standings: Standings

    def __new__(cls, standings: Standings) -> Self:
        """Bind the ``standings`` of every declared target."""
        self = super().__new__(cls)
        self._standings = standings
        return self

    def json_text(self) -> str:
        """Return the report as one JSON object with sorted keys."""
        every = self._standings
        totals = every.tier_totals()
        document: dict[str, Any] = {
            "version": 1,
            "met": every.met,
            "distance": {
                "total": every.excess,
                "tiers": {str(tier): n for tier, n in totals.items()},
            },
            "targets": [self._target(s) for s in every.each],
        }
        return json.dumps(document, sort_keys=True)

    @staticmethod
    def _target(s: Standing) -> dict[str, Any]:
        return {
            "check": s.check,
            "mode": s.target.mode.value,
            "allow": s.target.allow,
            "count": s.distance.count,
            "excess": s.excess,
            "met": s.met,
        }

    def lines(self) -> list[str]:
        """Return the report lines."""
        if self._standings.met:
            return [*(self._met(s) for s in self._standings.each), *self._debt()]
        return self._unmet()

    def _debt(self) -> list[str]:
        """Return what a met goal still owes: the gaps its allowances cover."""
        owed = sum(s.distance.count for s in self._standings.each)
        if not owed:
            return []
        noun = "allowed gap remains" if owed == 1 else "allowed gaps remain"
        return [
            f"{owed} {noun}. Fix them, then lower each check's allow to its new count."
        ]

    def _unmet(self) -> list[str]:
        every = self._standings
        tiers = ", ".join(f"tier {t}: {n}" for t, n in every.tier_totals().items())
        noun = "gap remains" if every.excess == 1 else "gaps remain"
        return [
            *GOAL.splitlines(),
            "",
            f"Where you are: the goal is NOT MET. {every.excess} {noun} ({tiers}).",
            *(self._stand(s) for s in every.each),
        ]

    @staticmethod
    def _met(s: Standing) -> str:
        met = f"The goal is met: the {s.check} check has "
        return met + f"{s.distance.count} gaps, {s.target.allow} allowed."

    @staticmethod
    def _stand(s: Standing) -> str:
        stance = "enforced" if s.target.mode.enforces else "advisory"
        allowed = f"{s.target.allow} allowed"
        return (
            f"The {s.check} check has {s.distance.count} ({allowed}); it is {stance}."
        )
