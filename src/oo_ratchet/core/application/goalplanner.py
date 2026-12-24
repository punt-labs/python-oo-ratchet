"""What to fix next: causes of the target's gaps, ranked, each with its advice."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from oo_ratchet.core.domain.causeparts import package_named
from oo_ratchet.core.domain.causes import Cause, Causes, UnknownCauseError
from oo_ratchet.core.domain.ranking import Ranker
from oo_ratchet.core.domain.remedies import Remedies

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing
    from oo_ratchet.core.domain.standings import Standings


@dataclass(frozen=True, slots=True)
class Step:
    """One fix to try: the cause, why it exists and what to do about it."""

    cause: Cause
    why: str
    advice: str


class Planner(Protocol):
    """Turns where the targets stand into the fixes to try, best first."""

    def steps(self, standings: Standings) -> tuple[Step, ...]:
        """Return a step for every cause to work now, best first."""
        ...


@dataclass(frozen=True, slots=True)
class DefaultPlanner:
    """The fixed, model-free planner: group, rank, attach fixed advice."""

    remedies: Remedies = field(default_factory=Remedies)

    def steps(self, standings: Standings) -> tuple[Step, ...]:
        """Return the steps for the unmet targets: enforced checks first.

        With every target met, the gaps the allowances cover are the work: an
        allowance is debt to pay down.
        """
        unmet = tuple(s for s in standings.each if not s.met)
        return self._steps(unmet or standings.each, self._rings(standings))

    def every_cause(self, standings: Standings) -> tuple[Step, ...]:
        """Return the steps of every gap, tolerated ones included, best first."""
        return self._steps(standings.each, self._rings(standings))

    def step(self, standings: Standings, cause_id: str) -> Step | None:
        """Return the step for ``cause_id``; ``None`` when no gap has that cause.

        Raises:
            UnknownCauseError: the id is malformed or names a check that no
                declared target covers.
        """
        rings = self._rings(standings)
        check = Causes(rings).check_of(cause_id)
        declared = {s.check for s in standings.each}
        if package_named(cause_id) is not None:
            declared |= {"design"} if "design-advisory" in declared else set()
        if check not in declared:
            msg = f"unknown cause id {cause_id!r}: no {check} target is declared"
            raise UnknownCauseError(msg)
        self._require_declared_ring(standings, rings, cause_id)
        steps = self._steps(standings.each, rings)
        return next((s for s in steps if s.cause.id == cause_id), None)

    def _require_declared_ring(
        self, standings: Standings, rings: dict[str, str], cause_id: str
    ) -> None:
        """Refuse an edge cause whose ring is not a declared layer."""
        ring = Causes(rings).ring_of(cause_id)
        reported = [s.layers for s in standings.each if s.layers is not None]
        declared = frozenset[str]().union(*reported)
        if ring is not None and reported and ring not in declared:
            msg = (
                f"unknown cause id {cause_id!r}: the layer {ring!r} is not declared "
                "(removed or misspelled); run "
                f"{self.remedies.command('goal show')} for the current causes"
            )
            raise UnknownCauseError(msg)

    @staticmethod
    def _rings(standings: Standings) -> dict[str, str]:
        return {m: r for s in standings.each for m, r in s.rings.items()}

    def _steps(
        self, standings: tuple[Standing, ...], rings: dict[str, str]
    ) -> tuple[Step, ...]:
        gaps = tuple(g for s in standings for g in s.distance.gaps)
        ranker = Ranker({s.check: s.target.mode for s in standings})
        causes = ranker.rank(Causes(rings).group(gaps)).causes
        return tuple(
            Step(c, self.remedies.why(c), self.remedies.advice(c)) for c in causes
        )
