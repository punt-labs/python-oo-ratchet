"""Aggregate scored coupling rows into a summary and PASS/FAIL grades."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.domain.metrics import Metric

from .packages import PackageMetrics
from .thresholds import COUPLING_METRICS, MAX_AGGREGATED, CouplingTargets


class CouplingScorer:
    """Summarize per-file coupling rows against coupling/cohesion thresholds.

    The rows are already scored (keys normalized repo-relative POSIX by the
    adapter that read the files), so this class holds no path and does no IO.
    """

    _results: list[dict[str, float | int | str]]
    _packages: tuple[PackageMetrics, ...]
    _caps: dict[str, dict[str, float]]
    _kinds: dict[str, str]

    def __new__(
        cls,
        results: list[dict[str, float | int | str]],
        packages: tuple[PackageMetrics, ...],
        caps: dict[str, dict[str, float]] | None = None,
        kinds: dict[str, str] | None = None,
    ) -> Self:
        """Hold the per-file results, the package metrics, caps and file kinds.

        ``caps`` defaults to no caps. ``kinds`` gives, by path, the kind of
        each file held to wider limits (``filekinds``); it defaults to none.
        """
        self = super().__new__(cls)
        self._results = results
        self._packages = packages
        self._caps = caps if caps is not None else {}
        self._kinds = kinds if kinds is not None else {}
        return self

    @property
    def kinds(self) -> dict[str, str]:
        """Return the kind of each file held to wider limits, by path."""
        return self._kinds

    @property
    def results(self) -> list[dict[str, float | int | str]]:
        """Return the per-file metric dicts."""
        return self._results

    @property
    def targets(self) -> CouplingTargets:
        """Return the targets each file is judged against, under its caps."""
        return CouplingTargets(self._caps, kinds=self._kinds)

    @property
    def packages(self) -> tuple[PackageMetrics, ...]:
        """Return the per-sub-package metrics."""
        return self._packages

    @property
    def files(self) -> frozenset[str]:
        """Return the repo-relative paths the scorer enumerated (parse-clean)."""
        return frozenset(str(r["file"]) for r in self._results if "error" not in r)

    @property
    def parse_errors(self) -> frozenset[str]:
        """Return the paths that failed to AST-parse (excluded from scoring)."""
        return frozenset(str(r["file"]) for r in self._results if "error" in r)

    @property
    def summary(self) -> dict[str, float]:
        """Return the aggregated metric summary across all scored files."""
        return _aggregate(self._results)

    @property
    def grades(self) -> dict[str, str]:
        """Return PASS/FAIL per aggregated metric.

        A file with a configured cap for a metric is judged against that cap.
        Otherwise a max-aggregated metric passes only if every file meets its
        own target (``__main__`` relaxation included), and an averaged metric
        compares the mean of the uncapped files with the strict table.
        """
        return _grades(self._results, self.targets, self._caps)

    def shown(self, metric: str) -> tuple[float, Metric]:
        """Return the value the table shows for ``metric`` and the limit it meets.

        A metric judged file by file shows one file's value beside that file's
        own limit: the largest value that fails, else the largest value. A
        mean belongs to no file and is shown beside the strict limit.
        """
        strict = COUPLING_METRICS.metric(metric)
        scores = _scores(self._results)[metric]
        if metric not in MAX_AGGREGATED:
            return _aggregated(metric, scores), strict
        limits = self.targets
        judged = [(v, limits.for_path(path).metric(metric)) for path, v in scores]
        failing = [pair for pair in judged if not pair[1].meets(pair[0])]
        return max(failing or judged, key=lambda pair: pair[0])

    @property
    def fail_count(self) -> int:
        """Return the number of aggregated metrics failing their threshold."""
        grades = _grades(self._results, self.targets, self._caps)
        return sum(1 for g in grades.values() if g == "FAIL")


type _Rows = list[dict[str, float | int | str]]
type _Scores = list[tuple[str, float]]


type _Caps = dict[str, dict[str, float]]


def _grades(results: _Rows, targets: CouplingTargets, caps: _Caps) -> dict[str, str]:
    """Return PASS/FAIL for each aggregated metric of ``results`` by ``targets``."""
    return {
        metric: "PASS" if _passes(metric, scores, (targets, caps)) else "FAIL"
        for metric, scores in _scores(results).items()
    }


def _passes(
    metric: str, scores: _Scores, judged_by: tuple[CouplingTargets, _Caps]
) -> bool:
    """Return whether ``metric`` passes, judging capped files against their caps."""
    targets, caps = judged_by
    if metric in MAX_AGGREGATED:
        return targets.all_meet(metric, scores)
    judged: _Scores = []
    rest: _Scores = []
    for path, value in scores:
        bucket = judged if metric in caps.get(path, {}) else rest
        bucket.append((path, value))
    if rest:
        # The mean belongs to no file, so it answers to the strict table.
        judged.append(("", _aggregated(metric, rest)))
    return targets.all_meet(metric, judged)


def _aggregate(results: _Rows) -> dict[str, float]:
    """Return each metric's maximum or three-place mean over the clean rows."""
    return {m: _aggregated(m, scores) for m, scores in _scores(results).items()}


def _aggregated(metric: str, scores: _Scores) -> float:
    """Return the maximum or the three-place mean of one metric's scores."""
    values = [value for _, value in scores]
    if metric in MAX_AGGREGATED:
        return max(values)
    return round(sum(values) / len(values), 3)


def _scores(results: _Rows) -> dict[str, _Scores]:
    """Return the (file, value) pairs of each metric some clean row carries."""
    clean = [row for row in results if "error" not in row]
    found = {
        metric: [(str(r["file"]), float(r[metric])) for r in clean if metric in r]
        for metric in COUPLING_METRICS.names
    }
    return {metric: scores for metric, scores in found.items() if scores}
