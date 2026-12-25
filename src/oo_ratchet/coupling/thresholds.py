"""The coupling gate's metrics and the targets each file is judged by.

``efferent_coupling`` is a ceiling: the import count may rise up to the file's
target and is bad only above it. A correct layering fix usually makes an outer
module import one more inner one, so comparing the count value by value
would reject it. Direction is the ``layers`` gate's job.

``max_lcom`` and ``avg_lcom`` are ceilings too: a cohesion score at or under
its target is good enough, so lowering it further earns nothing and a class
that gains a method within the target is not refused. Comparing the score
value by value paid for splitting classes that already met the target.

``public_names`` is a ceiling as well: a module that exposes a few names may
expose one more. Comparing the count value by value refused a new public
function in any existing module, so each one went into a module of its own.

A comparison honours a file's cap only as far as the comparison base's
``pyproject.toml`` grants it, so a change cannot raise its own limit.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.metrics import Metric, MetricSet

if TYPE_CHECKING:
    from collections.abc import Iterable

COUPLING_METRICS = MetricSet.from_table(
    {
        "efferent_coupling": ("<=", 10),
        "public_names": ("<=", 15),
        "circular_imports": ("==", 0),
        "max_lcom": ("<=", 0.8),
        "avg_lcom": ("<=", 0.5),
    },
    ceilings=("efferent_coupling", "public_names", "max_lcom", "avg_lcom"),
)

_MAIN_MODULE = "__main__.py"

# ``__main__.py`` legitimately wires many modules and exposes many command
# names, so it gets relaxed targets; the direction is the strict table's.
MAIN_METRICS = MetricSet(
    (
        Metric("public_names", "<=", 100, ceiling=True),
        Metric("efferent_coupling", "<=", 15, ceiling=True),
    )
)

# Metrics whose aggregate is the worst (max) across files; the rest average.
MAX_AGGREGATED = frozenset(
    {"efferent_coupling", "public_names", "circular_imports", "max_lcom"}
)


class CouplingTargets:
    """The target each file is judged against, under its configured caps.

    ``caps`` (exact repo-relative path -> metric -> cap, from
    ``CouplingConfig``) override the target for the named files only; a cap on
    an ``==`` metric is a ceiling. ``__main__.py`` gets the relaxed targets
    while every other file keeps the strict table. ``committed`` are the caps at
    the comparison base; with none, a ceiling is held at the default limit.
    """

    _caps: dict[str, dict[str, float]]

    _committed: dict[str, dict[str, float]]

    def __new__(
        cls,
        caps: dict[str, dict[str, float]] | None = None,
        committed: dict[str, dict[str, float]] | None = None,
    ) -> Self:
        """Hold the caps in force now and those granted at the comparison base.

        Each maps a path to its metric caps; both default to empty.
        """
        self = super().__new__(cls)
        self._caps = caps or {}
        self._committed = committed or {}
        return self

    def capped(self) -> dict[str, tuple[Metric, ...]]:
        """Return the metrics of each path capped now or at the base."""
        return {
            path: self._of(
                path, self._caps.get(path, {}), self._committed.get(path, {})
            )
            for path in self._caps.keys() | self._committed.keys()
        }

    @staticmethod
    def _of(
        path: str, own: dict[str, float], committed: dict[str, float]
    ) -> tuple[Metric, ...]:
        """Judge ``path`` by its own caps, held at what the base grants.

        Only a ceiling metric ranks against the held limit, so a tight cap the
        change deletes still binds its comparisons.
        """
        relaxed = path.rsplit("/", 1)[-1] == _MAIN_MODULE
        found: list[Metric] = []
        for name in sorted(own.keys() | committed.keys()):
            strict = COUPLING_METRICS.metric(name)
            default = CouplingTargets._judged(strict, {}, relaxed=relaxed)
            judged = CouplingTargets._judged(strict, own, relaxed=relaxed)
            found.append(judged.held_to(committed.get(name, default.target)))
        return tuple(found)

    def for_path(self, filepath: str) -> MetricSet:
        """Return the metrics as ``filepath`` is judged by them."""
        capped = self._caps.get(filepath, {})
        relaxed = filepath.rsplit("/", 1)[-1] == _MAIN_MODULE
        return MetricSet(
            tuple(
                self._judged(m, capped, relaxed=relaxed) for m in COUPLING_METRICS.items
            )
        )

    def all_meet(self, name: str, scores: Iterable[tuple[str, float]]) -> bool:
        """Return whether every score of the metric ``name`` meets its target.

        ``scores`` pairs a path with its value; each is judged as that path is.
        """
        return all(self.for_path(f).metric(name).meets(v) for f, v in scores)

    @staticmethod
    def _judged(strict: Metric, capped: dict[str, float], *, relaxed: bool) -> Metric:
        if strict.name in capped:
            return CouplingTargets._capped(strict.name, capped[strict.name])
        if relaxed and strict.name in MAIN_METRICS:
            return MAIN_METRICS.metric(strict.name)
        return strict

    @staticmethod
    def _capped(name: str, cap: float) -> Metric:
        strict = COUPLING_METRICS.metric(name)
        op = "<=" if strict.op == "==" else strict.op
        return Metric(name, op, cap, strict.ceiling)
