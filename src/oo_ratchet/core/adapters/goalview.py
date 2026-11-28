"""Render where a goal stands as the text an agent reads as its prompt."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.domain.goalspec import Mode

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing
    from oo_ratchet.core.domain.standings import Standings

GOAL = (
    "Goal: bring this Python package to the target declared in the\n"
    '[tool.oo-ratchet.goal] tables of pyproject.toml. A "gap" is one problem a\n'
    "check found. The target says how many gaps each check may have."
)


class GoalView:
    """The goal text for the declared targets: how far off, or that it is met."""

    _standings: Standings

    def __new__(cls, standings: Standings) -> Self:
        self = super().__new__(cls)
        self._standings = standings
        return self

    def json_text(self) -> str:
        """Return the report as one JSON object with sorted keys."""
        return json.dumps(self.document(), sort_keys=True)

    def document(self) -> dict[str, Any]:
        """Return the report as a JSON-ready dictionary."""
        every = self._standings
        totals = every.tier_totals()
        return {
            "version": 1,
            "met": every.met,
            "distance": {
                "total": every.excess,
                "tiers": {str(tier): n for tier, n in totals.items()},
            },
            "targets": [self._target(s) for s in every.each],
        }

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
            return [self._met(s) for s in self._standings.each]
        return self._unmet()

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
        stance = "enforced" if s.target.mode is Mode.ENFORCE else "advisory"
        allowed = f"{s.target.allow} allowed"
        return (
            f"The {s.check} check has {s.distance.count} ({allowed}); it is {stance}."
        )
