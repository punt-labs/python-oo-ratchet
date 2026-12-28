"""The per-gate comparison policy: the only thing that differs between gates."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.core.domain.scores import CompletedRow
from oo_ratchet.core.domain.verdicts import FileReview, MetricRow, Waiver

from .pathtargets import PathTargets

Row = Mapping[str, float]


@dataclass(frozen=True, slots=True)
class GatePolicy:
    """Which metrics a gate tracks and how two scores compare.

    ``must_improve``: a change must improve a metric on a touched file, unless a
    waiver applies or every touched file already meets every target with no
    regression.
    ``absolute_targets``: a new file is judged by the metrics' targets;
    otherwise it is only informational. A metric missing from the row of a
    tracked file is always judged by its target.
    ``lock_rows``: the in-tree baseline must equal the scores of every touched
    or rewritten file.
    ``in_tree_only``: an update compares with the in-tree rows alone, never with
    the merge-base rows (which only tell it which files are new), and counts
    every file it writes a delta for as improved, a new file included.
    ``detailed_refusals``: a refused bless names each metric's value and the
    target it broke.
    ``targets``: per-file replacements for a metric's target (see
    ``for_path``).
    ``names_neutral``: a bless also audits the changes that are neither worse
    nor better, those of a ceiling metric under its limit.
    """

    metrics: tuple[Metric, ...]
    must_improve: bool = True
    absolute_targets: bool = True
    lock_rows: bool = True
    in_tree_only: bool = False
    detailed_refusals: bool = False
    targets: PathTargets = field(default_factory=PathTargets)
    names_neutral: bool = False

    @classmethod
    def from_table(
        cls,
        table: Mapping[str, tuple[str, float]],
        ceilings: Collection[str] = (),
        *,
        must_improve: bool = True,
        absolute_targets: bool = True,
        lock_rows: bool = True,
    ) -> GatePolicy:
        """Build a policy from an ``{name: (op, target)}`` table."""
        metrics = tuple(
            Metric(name, op, target, name in ceilings)
            for name, (op, target) in table.items()
        )
        return cls(metrics, must_improve, absolute_targets, lock_rows)

    @property
    def names(self) -> tuple[str, ...]:
        """Return the tracked metric names in table order."""
        return tuple(m.name for m in self.metrics)

    def metric(self, name: str) -> Metric:
        """Return the named metric."""
        return next(m for m in self.metrics if m.name == name)

    def for_path(self, path: str) -> GatePolicy:
        """Return this policy with ``path``'s own targets, as it is judged."""
        if not self.targets.names(path):
            return self
        metrics = self.targets.metrics_for(path, self.metrics)
        return replace(self, metrics=metrics, targets=PathTargets())

    def changed_rows(
        self, rows: Mapping[str, Row], base: Mapping[str, Row]
    ) -> set[str]:
        """Return paths whose tracked values differ between ``rows`` and ``base``."""
        return {
            path
            for path, row in rows.items()
            if path in base
            and any(row.get(m.name) != base[path].get(m.name) for m in self.metrics)
        }

    def locked(self, intree: Row, current: Row) -> bool:
        """Return whether the in-tree row equals the current scores."""
        return all(intree.get(m.name) == current[m.name] for m in self._scored(current))

    def _scored(self, current: Row) -> list[Metric]:
        """Return the tracked metrics ``current`` has a value for."""
        return [m for m in self.metrics if m.name in current]

    def regressed(self, entry: Row, base: Row | None) -> list[str]:
        """Return the metrics of ``entry`` worse than ``base`` (none if new).

        A metric missing from ``base`` is judged by its target, never skipped.
        """
        if base is None:
            return []
        return [m for m in entry if self._worse(m, entry[m], base)]

    def refusals(self, entry: Row, rows: Sequence[Row]) -> list[str]:
        """Return the metrics worse than every comparison row.

        The merge-base row is what Check enforces; the in-tree row may hold an
        audited relaxation made earlier on the branch. A metric no worse than
        either is accepted.
        """
        if not rows:
            return []
        worse = set(entry).intersection(*(self.regressed(entry, r) for r in rows))
        return [m for m in entry if m in worse]

    def loosened(self, entry: Row, recorded: Row) -> list[str]:
        """Return the recorded metrics ``entry`` is worse on: the waivable ones."""
        return [m for m in self.regressed(entry, recorded) if m in recorded]

    @staticmethod
    def deltas(entry: Row, base: Row | None) -> dict[str, list[float]]:
        """Return the changed metrics as ``{metric: [old, new]}``; all if new."""
        if base is None:
            return {m: [0.0, v] for m, v in entry.items()}
        return {m: [base[m], v] for m, v in entry.items() if m in base and v != base[m]}

    def changes(
        self, entry: Row, old: Row
    ) -> tuple[dict[str, list[float]], dict[str, list[float]]]:
        """Split the changed metrics into (worse, strictly better) deltas.

        A metric ``old`` lacks is worse when nothing grants its value.
        """
        worse: dict[str, list[float]] = {}
        better: dict[str, list[float]] = {}
        for m, pair in self.deltas(entry, old).items():
            metric = self.metric(m)
            if not metric.better_or_equal(Metric.Change(pair[1], pair[0])):
                worse[m] = pair
            elif metric.strictly_better(Metric.Change(pair[1], pair[0])):
                better[m] = pair
        worse.update(
            {
                m: pair
                for m, pair in self._added(entry, old).items()
                if not self.metric(m).grants(pair[1])
            }
        )
        return worse, better

    @staticmethod
    def _added(entry: Row, old: Row) -> dict[str, list[float]]:
        """Return the metrics ``old`` lacks, counted from ``0.0``."""
        return {m: [0.0, v] for m, v in entry.items() if m not in old}

    def neutral(self, entry: Row, old: Row) -> dict[str, list[float]]:
        """Return the changes ``changes`` calls neither worse nor better."""
        if not self.names_neutral:
            return {}
        worse, better = self.changes(entry, old)
        changed = {**self.deltas(entry, old), **self._added(entry, old)}
        return {m: d for m, d in changed.items() if m not in worse and m not in better}

    def loosens(self, diff: dict[str, list[float]]) -> bool:
        """Return whether any ``[old, new]`` metric change in ``diff`` is worse."""
        return any(
            not self.metric(m).better_or_equal(Metric.Change(new, old))
            for m, (old, new) in diff.items()
        )

    def over_cap_and_regressed(self, entry: Row, base: Row | None) -> list[str]:
        """Return the metrics that refuse a scoped bless.

        A metric refuses only when it fails its target AND is worse than the
        recorded row. With no recorded value, failing the target refuses.
        """
        return [
            m
            for m, value in entry.items()
            if not self.metric(m).meets(value)
            and (base is None or m not in base or self._worse(m, value, base))
        ]

    def refusal(self, entry: Row, gated: Sequence[str]) -> str:
        """Return why a bless refused the metrics ``gated``."""
        if not self.detailed_refusals:
            return f"{', '.join(gated)} over cap and regressed"
        return "; ".join(
            f"{m}={entry[m]:g} fails {self.metric(m).op} "
            f"{self.metric(m).target:g} (over cap and regressed)"
            for m in gated
        )

    def improved_count(self, deltas: Mapping[str, Mapping[str, list[float]]]) -> int:
        """Return the files with a metric strictly better than before.

        Each file is judged by its own targets.
        """
        return sum(
            any(
                self.for_path(path).strictly_better(m, new, old)
                for m, (old, new) in d.items()
            )
            for path, d in deltas.items()
        )

    def strictly_better(self, metric: str, current: float, base: float) -> bool:
        """Return whether ``current`` strictly beats ``base``."""
        return self.metric(metric).strictly_better(Metric.Change(current, base))

    def review(
        self,
        path: str,
        current: Row,
        base: Row | None,
        intree: Row | None,
        waivers: Collection[Waiver],
    ) -> FileReview:
        """Judge one touched file against its base row."""
        if base is None:
            return self._review_new(path, current)
        return self._review_tracked(path, current, base, intree, waivers)

    def _review_new(self, path: str, current: Row) -> FileReview:
        rows: list[MetricRow] = []
        failed: list[str] = []
        for m in self._scored(current):
            val = current[m.name]
            status = m.grade(val) if self.absolute_targets else "INFO"
            if status == "FAIL":
                failed.append(m.name)
            rows.append(MetricRow(path, m.name, "NEW", f"{val:.3f}", "--", status))
        at_target = len(rows) == len(self.metrics) and not failed
        return FileReview(
            path,
            tuple(rows),
            tuple(failed),
            new_passes=self.absolute_targets and at_target,
            at_target=at_target,
        )

    def _review_tracked(
        self,
        path: str,
        current: Row,
        base: Row,
        intree: Row | None,
        waivers: Collection[Waiver],
    ) -> FileReview:
        rows: list[MetricRow] = []
        by_status: dict[str, list[str]] = {}
        absent = base.absent if isinstance(base, CompletedRow) else frozenset[str]()
        for m in self._scored(current):
            cur = current[m.name]
            locked = intree is not None and intree.get(m.name) == cur
            waived = locked and Waiver(path, m.name) in waivers
            reading = Metric.Reading(cur, base.get(m.name))
            status, shown = m.classify(reading, waived=waived), reading.shown()
            if m.name in absent and status != "PASS":  # no waiver covers it
                status, shown = "FAIL", ("not in base", *shown[1:])
            by_status.setdefault(status, []).append(m.name)
            if cur != base.get(m.name, cur) or status not in ("PASS", "IMPROVED"):
                rows.append(MetricRow(path, m.name, *shown, status))
        return FileReview(
            path,
            tuple(rows),
            tuple(by_status.get("REGRESSED", ())),
            tuple(by_status.get("RELAXED", ())),
            improved=bool(by_status.get("IMPROVED")),
            base_present=True,
            at_target=self._at_target(current),
            unplaced=tuple(by_status.get("FAIL", ())),
        )

    def _at_target(self, current: Row) -> bool:
        return all(m.name in current and m.meets(current[m.name]) for m in self.metrics)

    def _worse(self, name: str, value: float, base: Row) -> bool:
        m = self.metric(name)
        if name in base:
            return not m.better_or_equal(Metric.Change(value, base[name]))
        return not m.grants(value)

    def unknown(self, names: Iterable[str]) -> list[str]:
        """Return the names that are not tracked metrics."""
        tracked = {m.name for m in self.metrics}
        return [n for n in names if n not in tracked]
