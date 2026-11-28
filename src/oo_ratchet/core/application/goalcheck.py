"""Measure one declared target: ask its gauge for the gaps and judge the count."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self

from oo_ratchet.core.domain.distance import Distance, Standing

if TYPE_CHECKING:
    from oo_ratchet.core.domain.gaps import Gap
    from oo_ratchet.core.domain.goalspec import Target


class Gauge(Protocol):
    """Reads one check's gaps from the working tree."""

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        ...

    def gaps(self) -> tuple[Gap, ...]:
        """Return every gap the check finds."""
        ...

    def rings(self) -> dict[str, str]:
        """Return the layer of each module the check knows one for."""
        ...


class GoalCheck:
    """One declared target and the gauge that measures it."""

    _target: Target
    _gauge: Gauge

    def __new__(cls, target: Target, gauge: Gauge) -> Self:
        self = super().__new__(cls)
        self._target = target
        self._gauge = gauge
        return self

    def standing(self) -> Standing:
        """Measure the tree and return where the target stands."""
        distance = Distance(tuple(self._gauge.gaps()))
        rings = self._gauge.rings()
        return Standing(self._gauge.check, self._target, distance, rings)
