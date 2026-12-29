"""A metric's target and the direction-aware order of its values."""

from __future__ import annotations

import operator
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from operator import attrgetter
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class Metric:
    """One gated metric: an absolute target and which way is better.

    ``op`` is ``>=``, ``<=`` or ``==``. Values are ranked by badness, lower
    being better: the value for ``<=``, its negation for ``>=``, the distance
    to the target for ``==``. A ceiling metric is bad only above its target, so
    every value under the target ranks the same. ``held`` is the limit a
    comparison honours: it ranks a ceiling metric's values and decides what
    ``grants``, while ``meets`` still reads the target. So a raised target that
    is not committed yet loosens no comparison.
    """

    name: str
    op: str
    target: float
    ceiling: bool = False
    held: float | None = None

    @dataclass(frozen=True, slots=True)
    class Change:
        """A metric's value now and the value it is compared with."""

        current: float
        baseline: float

    @dataclass(frozen=True, slots=True)
    class Reading:
        """A metric's value now and at the base, ``None`` when it had none."""

        current: float
        base: float | None

        def shown(self) -> tuple[str, str, str]:
            """Return the base, current and delta cells; ``--`` without a base."""
            current = f"{self.current:.3f}"
            if self.base is None:
                return "--", current, "--"
            return f"{self.base:.3f}", current, f"{self.current - self.base:+.3f}"

    COMPARISONS: ClassVar[dict[str, Callable[[float, float], bool]]] = {
        ">=": operator.ge,
        "<=": operator.le,
        "==": operator.eq,
    }
    BADNESS: ClassVar[dict[str, Callable[[float, float], float]]] = {
        ">=": lambda value, _target: -value,
        "<=": lambda value, _target: value,
        "==": lambda value, target: abs(value - target),
    }

    def held_to(self, granted: float) -> Metric:
        """Return this metric ranking against ``granted``, never above the target."""
        return replace(self, held=min(self.target, granted))

    def meets(self, value: float) -> bool:
        """Return whether ``value`` satisfies the absolute target."""
        return self.COMPARISONS[self.op](value, self.target)

    def grade(self, value: float) -> str:
        """Return the status of a new file's ``value``: ``PASS`` or ``FAIL``."""
        return "PASS" if self.meets(value) else "FAIL"

    def grants(self, value: float) -> bool:
        """Return whether ``value`` is acceptable with no baseline to compare.

        It must meet the target, or the held limit when there is one.
        """
        return self.COMPARISONS[self.op](value, self._limit)

    def better_or_equal(self, change: Metric.Change) -> bool:
        """Return whether the current value is at least as good as the baseline."""
        return self._rank(change.current) <= self._rank(change.baseline)

    def strictly_better(self, change: Metric.Change) -> bool:
        """Return whether the current value is strictly better than the baseline."""
        return self._rank(change.current) < self._rank(change.baseline)

    def classify(self, reading: Metric.Reading, *, waived: bool) -> str:
        """Return the status of ``current`` against ``base``.

        A metric missing from the base row is judged by what ``grants``. A
        caller first completes the row from the base tree (``RowCompletion``),
        an empty row in full, so one is still missing only for a file that
        tree does not have. A hand-edited row is then judged against the base
        code: it hides no regression, and it earns must-improve credit only
        for a metric the change did improve.
        """
        if reading.base is None:
            refused = ("REGRESSED", "RELAXED")[waived]
            return (refused, "PASS")[self.grants(reading.current)]
        change = Metric.Change(reading.current, reading.base)
        verdicts = {
            (True, True): "IMPROVED",
            (False, True): "PASS",
            (False, False): ("REGRESSED", "RELAXED")[waived],
        }
        return verdicts[self.strictly_better(change), self.better_or_equal(change)]

    def over(self, value: float) -> float:
        """Return how far ``value`` misses the target, 0 when it meets it.

        A limit above zero sizes the miss as a share of the limit, so 18
        against ``<= 5`` is 2.6 and a module twice its size limit is 1. A
        target of zero has no share to take, so the miss is the value itself.
        """
        if self.meets(value):
            return 0.0
        miss = abs(value - self.target)
        return miss / self.target if self.target > 0 else miss

    def describe(self) -> str:
        """Return the ``op target`` label."""
        return f"{self.op} {self.target}"

    @property
    def _limit(self) -> float:
        return self.target if self.held is None else self.held

    def _rank(self, value: float) -> float:
        floor = self._limit if self.ceiling else float("-inf")
        return self.BADNESS[self.op](max(value, floor), self.target)


@dataclass(frozen=True, slots=True)
class MetricSet:
    """The metrics one gate tracks, in table order."""

    items: tuple[Metric, ...]

    @classmethod
    def from_table(
        cls,
        table: Mapping[str, tuple[str, float]],
        ceilings: Collection[str] = (),
    ) -> MetricSet:
        """Build the set from an ``{name: (op, target)}`` table."""
        return cls(
            tuple(
                Metric(name, op, target, name in ceilings)
                for name, (op, target) in table.items()
            )
        )

    @property
    def names(self) -> tuple[str, ...]:
        """Return the metric names in table order."""
        return tuple(m.name for m in self.items)

    @property
    def ceilings(self) -> tuple[str, ...]:
        """Return the names of the ceiling metrics."""
        return tuple(m.name for m in filter(attrgetter("ceiling"), self.items))

    def metric(self, name: str) -> Metric:
        """Return the named metric."""
        return {m.name: m for m in self.items}[name]

    def __contains__(self, name: object) -> bool:
        return name in self.names
