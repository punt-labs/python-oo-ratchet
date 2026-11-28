"""Render where a goal stands as the text an agent reads as its prompt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.goalspec import Mode

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing

GOAL = (
    "Goal: bring this Python package to the target declared in the\n"
    '[tool.oo-ratchet.goal] tables of pyproject.toml. A "gap" is one problem a\n'
    "check found. The target says how many gaps each check may have."
)


class GoalView:
    """The goal text for the declared targets: how far off, or that each is met."""

    _standings: tuple[Standing, ...]

    def __new__(cls, *standings: Standing) -> Self:
        self = super().__new__(cls)
        self._standings = standings
        return self

    def lines(self) -> list[str]:
        """Return the report lines: one per target, led by the goal when unmet."""
        unmet = self._unmet()
        if unmet:
            return self._unmet_lines(unmet)
        return [self._met(s) for s in self._standings]

    def _unmet(self) -> list[Standing]:
        return [s for s in self._standings if not s.met]

    def _unmet_lines(self, unmet: list[Standing]) -> list[str]:
        return [
            *GOAL.splitlines(),
            "",
            self._summary(unmet),
            *(self._line(s) for s in self._standings),
        ]

    @staticmethod
    def _summary(unmet: list[Standing]) -> str:
        merged = sum((s.distance for s in unmet[1:]), unmet[0].distance)
        tiers = ", ".join(f"tier {t}: {n}" for t, n in merged.tier_totals().items())
        noun = "gap remains" if merged.count == 1 else "gaps remain"
        return f"Where you are: the goal is NOT MET. {merged.count} {noun} ({tiers})."

    @staticmethod
    def _met(s: Standing) -> str:
        return f"The goal is met: the {s.check} check has {GoalView._count(s)}."

    @classmethod
    def _line(cls, s: Standing) -> str:
        if s.met:
            return f"The {s.check} check has {cls._count(s)}; it is met."
        stance = "enforced" if s.target.mode is Mode.ENFORCE else "advisory"
        count = f"{s.distance.count} ({s.target.allow} allowed)"
        return f"The {s.check} check has {count}; it is {stance}."

    @staticmethod
    def _count(s: Standing) -> str:
        return f"{s.distance.count} gaps, {s.target.allow} allowed"
