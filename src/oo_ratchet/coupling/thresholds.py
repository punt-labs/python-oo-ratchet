"""The coupling gate's metrics and the targets each file is judged by.

``efferent_coupling`` is a ceiling: the import count may rise up to the file's
target and is bad only above it. A correct layering fix usually makes an outer
module import one more inner one, and comparing the count value by value
refused that (PL-1900). Direction is the ``layers`` gate's job.

A comparison honours a file's cap only as far as the comparison base's
``pyproject.toml`` grants it, so a change cannot raise its own limit.
"""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.metrics import Metric, MetricSet

COUPLING_METRICS = MetricSet.from_table(
    {
        "efferent_coupling": ("<=", 10),
        "public_names": ("<=", 15),
        "circular_imports": ("==", 0),
        "max_lcom": ("<=", 0.8),
        "avg_lcom": ("<=", 0.5),
    },
    ceilings=("efferent_coupling",),
)

_MAIN_MODULE = "__main__.py"

# ``__main__.py`` legitimately wires many modules and exposes many command
# names, so it gets relaxed targets; the direction is the strict table's.
MAIN_METRICS = MetricSet(
    (
        Metric("public_names", "<=", 100),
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
        self = super().__new__(cls)
        self._caps = caps or {}
        self._committed = committed or {}
        return self

    def capped(self) -> dict[str, tuple[Metric, ...]]:
        """Return each configured path's caps as metrics."""
        return {
            path: tuple(
                self._held(path, self._capped(name, cap), self._committed)
                for name, cap in caps.items()
            )
            for path, caps in self._caps.items()
        }

    @staticmethod
    def _is_main(path: str) -> bool:
        """Return whether the repository key ``path`` names the entry module."""
        return path.rsplit("/", 1)[-1] == _MAIN_MODULE

    @staticmethod
    def _held(
        path: str, metric: Metric, committed: dict[str, dict[str, float]]
    ) -> Metric:
        """Hold a cap's comparisons at what the base already grants.

        Only a ceiling metric ranks against the held limit.
        """
        table = MAIN_METRICS if CouplingTargets._is_main(path) else COUPLING_METRICS
        default = table.metric(metric.name).target
        return metric.held_to(committed.get(path, {}).get(metric.name, default))

    def for_path(self, filepath: str) -> MetricSet:
        """Return the metrics as ``filepath`` is judged by them."""
        capped = self._caps.get(filepath, {})
        relaxed = self._is_main(filepath)
        return MetricSet(
            tuple(
                self._judged(m, capped, relaxed=relaxed) for m in COUPLING_METRICS.items
            )
        )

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
