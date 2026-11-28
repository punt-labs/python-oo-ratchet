"""What to fix next: causes of the unmet target, ranked, each with its advice."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from oo_ratchet.core.domain.causes import Cause, Causes, UnknownCauseError
from oo_ratchet.core.domain.ranking import Ranker
from oo_ratchet.core.domain.remedies import Remedies

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing


@dataclass(frozen=True, slots=True)
class Step:
    """One fix to try: the cause, why it exists and what to do about it."""

    cause: Cause
    why: str
    advice: str


class Planner(Protocol):
    """Turns where a target stands into the fixes to try, best first."""

    def steps(self, standing: Standing) -> tuple[Step, ...]:
        """Return a step for every cause, in the order to work on them."""
        ...


@dataclass(frozen=True, slots=True)
class DefaultPlanner:
    """The fixed, model-free planner: group, rank, attach fixed advice."""

    remedies: Remedies = field(default_factory=Remedies)

    def steps(self, standing: Standing) -> tuple[Step, ...]:
        """Return the steps for ``standing``, enforced checks and big problems first."""
        causes = Causes(standing.rings).group(standing.distance.gaps)
        ranker = Ranker({standing.check: standing.target.mode})
        return tuple(
            Step(c, self.remedies.why(c), self.remedies.advice(c))
            for c in ranker.rank(causes).causes
        )

    def step(self, standing: Standing, cause_id: str) -> Step | None:
        """Return the step for ``cause_id``; ``None`` when no gap has it any more.

        Raises UnknownCauseError when the id is malformed or names a check that
        ``standing`` does not cover.
        """
        check = Causes(standing.rings).check_of(cause_id)
        if check != standing.check:
            msg = f"unknown cause id {cause_id!r}: no {check} target is declared"
            raise UnknownCauseError(msg)
        return next((s for s in self.steps(standing) if s.cause.id == cause_id), None)
