"""Render where a goal stands as the text an agent reads as its prompt."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.domain.goalspec import Mode

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing

GOAL = (
    "Goal: bring this Python package to the target declared in the\n"
    '[tool.oo-ratchet.goal] tables of pyproject.toml. A "gap" is one problem a\n'
    "check found. The target says how many gaps each check may have."
)


class GoalView:
    """The goal text for one target: how far off it is, or that it is met."""

    _standing: Standing

    def __new__(cls, standing: Standing) -> Self:
        self = super().__new__(cls)
        self._standing = standing
        return self

    def json_text(self) -> str:
        """Return the report as one JSON object with sorted keys."""
        s = self._standing
        totals = s.distance.tier_totals()
        document: dict[str, Any] = {
            "version": 1,
            "met": s.met,
            "distance": {
                "total": s.distance.count,
                "tiers": {str(tier): n for tier, n in totals.items()},
            },
            "targets": [
                {
                    "check": s.check,
                    "mode": s.target.mode.value,
                    "allow": s.target.allow,
                    "count": s.distance.count,
                    "excess": s.excess,
                    "met": s.met,
                }
            ],
        }
        return json.dumps(document, sort_keys=True)

    def lines(self) -> list[str]:
        """Return the report lines."""
        s = self._standing
        allowed = f"{s.target.allow} allowed"
        if s.met:
            met = f"The goal is met: the {s.check} check has "
            return [met + f"{s.distance.count} gaps, {allowed}."]
        tiers = ", ".join(f"tier {t}: {n}" for t, n in s.distance.tier_totals().items())
        count = s.distance.count
        noun = "gap remains" if count == 1 else "gaps remain"
        stance = "enforced" if s.target.mode is Mode.ENFORCE else "advisory"
        return [
            *GOAL.splitlines(),
            "",
            f"Where you are: the goal is NOT MET. {count} {noun} ({tiers}).",
            f"The {s.check} check has {count} ({allowed}); it is {stance}.",
        ]
