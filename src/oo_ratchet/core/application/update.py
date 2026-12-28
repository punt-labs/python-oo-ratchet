"""Update: write the baseline for the files a change touched, never loosening."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Self

from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Measurement, Rows
from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .auditedwrite import AuditedWrite
from .bases import Bases
from .operation import Operation
from .ports import History

Deltas = dict[str, dict[str, list[float]]]


class _Reconciliation:
    """A measured tree set against the stored rows and the renames since the base.

    A stored row is stale when its file is neither present nor the source of a
    rename whose target is present. The scan is complete: every file scored.
    """

    _measured: Measurement
    _stored: Rows
    _renames: dict[str, str]

    def __new__(
        cls, measured: Measurement, stored: Rows, renames: dict[str, str]
    ) -> Self:
        self = super().__new__(cls)
        self._measured = measured
        self._stored = stored
        self._renames = renames
        return self

    def rows(self) -> Rows:
        """Return the rows of every scored file."""
        return self._measured.metrics()

    def touched(self) -> frozenset[str]:
        """Return the scored files and the stale rows, which a rewrite drops."""
        return self._measured.paths | self._stale()

    def _stale(self) -> set[str]:
        present = self._measured.paths
        kept = present | {o for n, o in self._renames.items() if n in present}
        return {path for path in self._stored if path not in kept}


@dataclass(frozen=True, slots=True)
class UpdatePlan:
    """Which files an update touches, plus rename and prune intent.

    It is built from a complete scan (``Measurement.complete``): a module that
    did not parse stops the update before a plan exists. ``base_rows`` is
    the baseline at the merge base; rows are compared against it as Check
    does, so a later commit may give back part of an earlier commit's gain
    while no worse than the base. ``base`` is that commit, ``None`` when none
    resolves; a row lacking a metric is completed from its tree. ``recorded``
    is the whole base baseline, whether or not the gate compares with it.
    """

    current: Rows
    touched: frozenset[str]
    renames: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    base_rows: Rows | None = None
    base: str | None = None
    recorded: Rows | None = None

    @classmethod
    def reconciling(
        cls, measured: Measurement, stored: Rows, renames: dict[str, str]
    ) -> UpdatePlan:
        """Return the plan that rewrites every scored file and drops stale rows.

        A stored row is stale when its file is neither present nor the source
        of a rename whose target is present.
        """
        plan = _Reconciliation(measured, stored, renames)
        return cls(plan.rows(), plan.touched(), renames)

    def at_base(self, base: str | None, recorded: Rows | None) -> UpdatePlan:
        """Return this plan at ``base``, whose baseline is ``recorded``."""
        return replace(self, base=base, recorded=recorded)

    def comparison_rows(self, stored: Rows, path: str) -> list[dict[str, float]]:
        """Return the merge-base row, then the in-tree row; a rename uses its source.

        An in-tree row dropped since the base (its file was deleted) leaves the
        base row to compare with.
        """
        old = self.renames.get(path, path)
        held = path in stored or old in stored
        kept = stored if held else self.recorded or {}
        sources = (self.base_rows or {}, kept)
        found = ((rows.get(path) or rows.get(old)) for rows in sources)
        return [row for row in found if row is not None]

    def adds(self, history: History, path: str) -> bool:
        """Return whether the branch added ``path``, so no recorded row binds it.

        The base tree has neither it nor its rename source, and neither has a row
        in the baseline committed at the base or at HEAD: a stale base makes a
        file main already scored look added, and that row still binds. With no
        base, or a base baseline that is absent or ``{}``, nothing is added.
        """
        base = self.base
        if base is None or not self.recorded:
            return False
        names = {path, self.renames.get(path, path)}
        if any(history.exists_at(base, name) for name in names):
            return False
        return names.isdisjoint({*self.recorded, *(history.baseline_at("HEAD") or {})})


class Update(Operation):
    """Scope the touched files from the merge base, then apply the plan."""

    def run(
        self, *, base_ref: str | None, require_base: bool, source: str | None
    ) -> Verdict:
        """Update the rows of files in ``base..work tree``; never loosens.

        Fails closed on an unresolvable base rather than sweeping the whole
        tree. Genuine first adoption (no in-tree baseline) bootstraps it.
        """
        measured = self._source.measure().complete()
        current = measured.metrics()
        base = self._history.resolve(base_ref)
        if base is None:
            if require_base:
                return Verdict.refused(Bases.required(base_ref))
            if self._store.exists():
                return Verdict.refused(Bases.stale(base_ref))
            plan = UpdatePlan(current, frozenset(current))
        else:
            plan = self._scoped(base, measured)
        return PlanApplier(self._policy, self._ports).apply(plan, source)

    def _scoped(self, base: str, measured: Measurement) -> UpdatePlan:
        current = measured.metrics()
        diff = self._history.changes_since(base)
        recorded = self._history.baseline_at(base)
        base_rows = None if self._policy.in_tree_only else recorded
        scored = current.keys()
        stored = self._store.rows()
        touched = (
            {
                p
                for p in diff.python_files()
                if p in scored or not self._source.exists(p)
            }
            | self._vanished(stored, set(diff.renames.values()))
            | (self._policy.changed_rows(stored, base_rows or {}) & current.keys())
        )
        return UpdatePlan(
            current,
            frozenset(touched),
            diff.renames,
            base_rows=base_rows,
        ).at_base(base, recorded)

    def _vanished(self, stored: Rows, carried: set[str]) -> set[str]:
        """Return rows whose file is gone, bar rename sources (the carried base)."""
        return {p for p in stored if p not in carried and not self._source.exists(p)}


@dataclass(slots=True)
class _Tally:
    """What one update run has done so far: rows, refusals, deltas, removals."""

    rows: Rows
    renames: dict[str, str]
    refused: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    deltas: Deltas = field(default_factory=lambda: Deltas())
    removed: list[str] = field(default_factory=lambda: list[str]())

    def settle(
        self,
        path: str,
        entry: dict[str, float],
        regressed: list[str],
        changes: dict[str, list[float]],
        absent: frozenset[str],
    ) -> None:
        """Record one file: refuse its ``regressed`` metrics, else take ``entry``.

        A refused metric in ``absent``, one the base tree has no file for, is
        reported apart. A refusal keeps the rename source's row so the carry
        survives to the next run. An accepted row drops that row.
        """
        if regressed:
            for metric in regressed:
                kind = "not-in-base" if metric in absent else "regression"
                self.refused[f"{path}: {metric}"] = kind
            return
        self.rows[path] = entry
        if changes:
            self.deltas[path] = changes
        if path in self.renames:
            self.drop(self.renames[path])

    def failures(self) -> tuple[Failure, ...]:
        """Return one failure for each kind of refusal."""
        found = (
            (kind, tuple(s for s, k in self.refused.items() if k == kind))
            for kind in ("regression", "not-in-base")
        )
        return tuple(Failure(kind, subjects) for kind, subjects in found if subjects)

    def drop(self, path: str) -> None:
        """Remove the row of ``path`` (a rename source), noting the removal."""
        if path in self.rows:
            del self.rows[path]
            self.removed.append(path)

    def audit(
        self,
        scored: int,
        found: tuple[int, list[str]],
        origin: tuple[str | None, str | None],
    ) -> AuditRecord:
        """Return this run's audit record.

        ``found`` is (improved, backfilled); ``origin`` is (commit, source).
        """
        improved, backfilled = found
        commit, source = origin
        return AuditRecord(
            verdict="pass" if not self.refused else "fail",
            deltas=self.deltas,
            files_scored=scored,
            files_improved=improved,
            files_regressed=len({r.split(": ")[0] for r in self.refused}),
            removed=tuple(sorted(self.removed)),
            source=source,
            commit=commit,
            extra={"backfilled": backfilled} if backfilled else {},
        )


class PlanApplier(Operation):
    """Write an ``UpdatePlan``, refusing per-metric regressions.

    A renamed file is compared against its predecessor's row; a refusal keeps
    that row so the carry survives to the next run; a rename source whose
    target is present is never dropped as a false deletion.
    """

    def apply(self, plan: UpdatePlan, source: str | None) -> Verdict:
        """Write the plan, append the audit record, and report."""
        stored = self._store.rows()
        tally = _Tally(dict(stored), plan.renames)
        backfilled = sorted(
            plan.current.keys() - stored.keys() - plan.touched - plan.renames.keys()
        )
        tally.rows.update({p: plan.current[p] for p in backfilled})
        for path in sorted(plan.touched):
            if path in plan.current:
                self._write(plan, stored, tally, path)
            else:
                tally.drop(path)
        improved = self._improved(plan, stored, tally.deltas)
        record = tally.audit(
            len(plan.current),
            (improved, backfilled),
            (self._history.head(), source),
        )
        AuditedWrite(self._store, self._audit).save(tally.rows, record)
        failures = tally.failures()
        return Verdict(
            failures=failures,
            improved=improved,
            removed=tuple(tally.removed),
            written=tuple(backfilled) if not failures else (),
        )

    def _write(self, plan: UpdatePlan, stored: Rows, tally: _Tally, path: str) -> None:
        entry = plan.current[path]
        completion = self._completion(plan.base)
        compared = [
            done
            for row in plan.comparison_rows(stored, path)
            if (done := completion.complete(path, row, entry)) is not None
        ]
        regressed = self._policy.for_path(path).refusals(entry, compared)
        if regressed and plan.adds(self._history, path):
            regressed = []
        changes = self._policy.deltas(entry, compared[-1] if compared else None)
        absent = compared[0].absent if compared else frozenset[str]()
        tally.settle(path, entry, regressed, changes, absent)

    def _improved(self, plan: UpdatePlan, stored: Rows, deltas: Deltas) -> int:
        """Count the files with a strictly better metric.

        An in-tree-only gate also counts each new file; the others count only
        files with a prior row.
        """
        prior = stored.keys() | (plan.base_rows or {}).keys()
        known = {p: d for p, d in deltas.items() if {p, plan.renames.get(p)} & prior}
        fresh = len(deltas) - len(known) if self._policy.in_tree_only else 0
        return fresh + self._policy.improved_count(known)
