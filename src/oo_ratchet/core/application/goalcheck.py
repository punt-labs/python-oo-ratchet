"""Measure one declared target: ask its gauge for the gaps and judge the count."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing
    from oo_ratchet.core.domain.goalspec import Target

    from .goalports import Gauge


class GoalCheck:
    """One declared target and the gauge that measures it."""

    _target: Target
    _gauge: Gauge

    def __new__(cls, target: Target, gauge: Gauge) -> Self:
        """Pair a ``target`` with the ``gauge`` that measures it."""
        self = super().__new__(cls)
        self._target = target
        self._gauge = gauge
        return self

    def standing(self) -> Standing:
        """Measure the tree and return where the target stands."""
        return self._gauge.measure(self._target)
