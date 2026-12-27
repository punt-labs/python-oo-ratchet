"""The coupling gate's metrics and the targets each file is judged by.

``efferent_coupling`` is a ceiling: the import count may rise up to the file's
target and is bad only above it. A correct layering fix usually makes an outer
module import one more inner one, so comparing the count value by value
would reject it. Direction is the ``layers`` gate's job.

``max_lcom`` and ``avg_lcom`` are ceilings too: a cohesion score at or under
its target is good enough, so lowering it further earns nothing and a class
that gains a method within the target is not refused. Comparing the score
value by value paid for splitting classes that already met the target. Both
have one target. A file's average is never above its worst class, so the
average fails no file whose classes each meet the class limit: a lower
target for the average failed a file's only class at a score the class limit
allows, and a second, unrelated class in the file lowered it.

``public_names`` is a ceiling as well: a module that exposes a few names may
expose one more. Comparing the count value by value refused a new public
function in any existing module, so each one went into a module of its own.

Three kinds of file are held to wider limits, because the count is what the
file is for (``KIND_METRICS``): ``__main__.py``, a module of the entry ring
of the layers table, and a package ``__init__.py`` that only lists names.

A comparison honours a file's cap only as far as the comparison base's
``pyproject.toml`` grants it, so a change cannot raise its own limit.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.metrics import Metric, MetricSet

from .filekinds import LISTING, WIRING

if TYPE_CHECKING:
    from collections.abc import Iterable

COUPLING_METRICS = MetricSet.from_table(
    {
        "efferent_coupling": ("<=", 10),
        "public_names": ("<=", 15),
        "circular_imports": ("==", 0),
        "max_lcom": ("<=", 0.8),
        "avg_lcom": ("<=", 0.8),
    },
    ceilings=("efferent_coupling", "public_names", "max_lcom", "avg_lcom"),
)

_MAIN_MODULE = "__main__.py"

# ``__main__.py`` legitimately wires many modules and exposes many command
# names, so it gets relaxed targets; the direction is the strict table's.
MAIN_METRICS = MetricSet(
    (
        Metric("public_names", "<=", 100, ceiling=True),
        Metric("efferent_coupling", "<=", 20, ceiling=True),
    )
)

KIND_METRICS = {
    # A module of the entry ring imports what it wires together.
    WIRING: MetricSet((Metric("efferent_coupling", "<=", 20, ceiling=True),)),
    # A listing imports one module for each group of names it lists.
    LISTING: MetricSet(
        (
            Metric("public_names", "<=", 100, ceiling=True),
            Metric("efferent_coupling", "<=", 100, ceiling=True),
        )
    ),
}
"""The relaxed targets of each kind of file ``filekinds`` names."""

_ORDINARY = MetricSet(())

# Metrics whose aggregate is the worst (max) across files; the rest average.
MAX_AGGREGATED = frozenset(
    {"efferent_coupling", "public_names", "circular_imports", "max_lcom"}
)


class CouplingTargets:
    """The target each file is judged against, under its kind and its caps.

    ``caps`` (exact repo-relative path -> metric -> cap, from
    ``CouplingConfig``) override the target for the named files only; a cap on
    an ``==`` metric is a ceiling. ``__main__.py`` and each path of ``kinds``
    get the relaxed targets of their kind while every other file keeps the
    strict table. ``committed`` are the caps at the comparison base; with
    none, a ceiling is held at the default limit.
    """

    _caps: dict[str, dict[str, float]]

    _committed: dict[str, dict[str, float]]

    _kinds: dict[str, str]

    def __new__(
        cls,
        caps: dict[str, dict[str, float]] | None = None,
        committed: dict[str, dict[str, float]] | None = None,
        kinds: dict[str, str] | None = None,
    ) -> Self:
        """Hold the caps in force now, those of the base, and the file kinds.

        Each of the first two maps a path to its metric caps; ``kinds`` maps a
        path to its kind (``filekinds``). All default to empty.
        """
        self = super().__new__(cls)
        self._caps = caps or {}
        self._committed = committed or {}
        self._kinds = kinds or {}
        return self

    def capped(self) -> dict[str, tuple[Metric, ...]]:
        """Return the metrics of each path capped now or at the base, or of a kind."""
        paths = self._caps.keys() | self._committed.keys() | self._kinds.keys()
        return {path: self._of(path) for path in paths}

    def _relaxed(self, path: str) -> MetricSet:
        """Return the relaxed targets of the kind of ``path``, none for most."""
        if path.rsplit("/", 1)[-1] == _MAIN_MODULE:
            return MAIN_METRICS
        return KIND_METRICS.get(self._kinds.get(path, ""), _ORDINARY)

    def _of(self, path: str) -> tuple[Metric, ...]:
        """Judge ``path`` by its own caps, held at what the base grants.

        Only a ceiling metric ranks against the held limit, so a tight cap the
        change deletes still binds its comparisons.
        """
        own = self._caps.get(path, {})
        committed = self._committed.get(path, {})
        relaxed = self._relaxed(path)
        found: list[Metric] = []
        for name in sorted(own.keys() | committed.keys() | set(relaxed.names)):
            strict = COUPLING_METRICS.metric(name)
            default = self._judged(strict, {}, relaxed)
            judged = self._judged(strict, own, relaxed)
            found.append(judged.held_to(committed.get(name, default.target)))
        return tuple(found)

    def for_path(self, filepath: str) -> MetricSet:
        """Return the metrics as ``filepath`` is judged by them."""
        capped = self._caps.get(filepath, {})
        relaxed = self._relaxed(filepath)
        return MetricSet(
            tuple(self._judged(m, capped, relaxed) for m in COUPLING_METRICS.items)
        )

    def all_meet(self, name: str, scores: Iterable[tuple[str, float]]) -> bool:
        """Return whether every score of the metric ``name`` meets its target.

        ``scores`` pairs a path with its value; each is judged as that path is.
        """
        return all(self.for_path(f).metric(name).meets(v) for f, v in scores)

    @staticmethod
    def _judged(strict: Metric, capped: dict[str, float], relaxed: MetricSet) -> Metric:
        if strict.name in capped:
            return CouplingTargets._capped(strict.name, capped[strict.name])
        if strict.name in relaxed:
            return relaxed.metric(strict.name)
        return strict

    @staticmethod
    def _capped(name: str, cap: float) -> Metric:
        strict = COUPLING_METRICS.metric(name)
        op = "<=" if strict.op == "==" else strict.op
        return Metric(name, op, cap, strict.ceiling)
