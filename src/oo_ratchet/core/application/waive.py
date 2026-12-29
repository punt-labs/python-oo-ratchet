"""Waive and RebaselineFiles: the audited ways to loosen a baseline."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Self

from oo_ratchet.core.application.policy import GatePolicy
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import CompletedRow, Rows
from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .auditedwrite import AuditedWrite
from .baserecord import BaseRecord
from .blessbase import BlessBase
from .coverage import Coverage
from .operation import Operation

Deltas = dict[str, dict[str, list[float]]]


class _RowChanges:
    """The metrics that differ between the recorded rows and the current ones.

    A metric the old row lacks counts from ``0.0``; one the new row lacks (the
    scorer does not emit it) counts to ``0.0``. Only the policy's metrics
    judge a file with an old row: it is ``lost`` when one is worse, ``gained``
    when none is worse and one is strictly better. A metric the policy does not
    track stays in ``deltas`` but makes a file neither.
    """

    _deltas: Deltas
    _lost: frozenset[str]
    _gained: frozenset[str]

    def __new__(cls, policy: GatePolicy, old: Rows, new: Rows) -> Self:
        """Diff the ``old`` rows against the ``new`` ones under ``policy``."""
        self = super().__new__(cls)
        self._deltas = {
            path: diff
            for path, entry in new.items()
            if (diff := cls._diff(old.get(path, {}), entry))
        }
        judged = cls._judged(policy, self._deltas, old)
        self._lost = frozenset(
            p for p, d in judged.items() if policy.for_path(p).loosens(d)
        )
        self._gained = (
            frozenset(p for p, d in judged.items() if policy.improved_count({p: d}))
            - self._lost
        )
        return self

    @staticmethod
    def _judged(policy: GatePolicy, deltas: Deltas, old: Rows) -> Deltas:
        """Return the changes of files with an old row, in the policy's metrics."""
        gated = set(policy.names)
        return {
            path: {m: d for m, d in deltas[path].items() if m in gated}
            for path in deltas.keys() & old.keys()
        }

    @property
    def deltas(self) -> Deltas:
        """Return ``{path: {metric: [old, new]}}`` for every changed file."""
        return self._deltas

    @property
    def gained(self) -> int:
        """Return how many files with an old row changed for the better."""
        return len(self._gained)

    @property
    def lost(self) -> int:
        """Return how many files with an old row changed for the worse."""
        return len(self._lost)

    @staticmethod
    def _diff(old: dict[str, float], entry: dict[str, float]) -> dict[str, list[float]]:
        names = [*entry, *(m for m in old if m not in entry)]  # scorer order first
        pairs = {m: [old.get(m, 0.0), entry.get(m, 0.0)] for m in names}
        # A new metric is always a change (it counts from 0.0); a retired one
        # changes only if its old value was not the 0.0 it is reported as.
        return {
            m: pair for m, pair in pairs.items() if m not in old or pair[0] != pair[1]
        }


@dataclass(slots=True)
class _Bless:
    """What a scoped bless granted: waived loosenings, gains, file classes."""

    waived: Deltas = field(default_factory=lambda: Deltas())
    gains: Deltas = field(default_factory=lambda: Deltas())
    neutral: Deltas = field(default_factory=lambda: Deltas())
    regressed: set[str] = field(default_factory=lambda: set[str]())
    improved: set[str] = field(default_factory=lambda: set[str]())

    def record(
        self,
        path: str,
        waived: dict[str, list[float]],
        gains: dict[str, list[float]],
    ) -> None:
        """Record the loosenings and gains of ``path`` against its base row."""
        if waived:
            self.waived[path] = waived
            self.regressed.add(path)
        if gains:
            self.gains[path] = gains
            self.improved.add(path)

    def extra(self) -> dict[str, object]:
        """Return the audit keys beside the waivers."""
        within = {"within_limit": self.neutral} if self.neutral else {}
        return {"improved": self.gains, **within}


class Waive(Operation):
    """Loosen the baseline with a stated reason: one file, or the whole tree."""

    def relax(
        self,
        path: str,
        *,
        justify: str,
        source: str | None,
        base_ref: str | None = None,
    ) -> Verdict:
        """Record ``path``'s scores and a waiver for each metric they loosen.

        Write one file's current metrics even if looser, with a justification.
        """
        if not justify.strip():
            return Verdict.refused(Failure("blank-justification"))
        measured = self._source.measure().complete()
        current = measured.metrics()
        entry = current.get(path)
        if entry is None:
            return Verdict.refused(Failure("not-scored", (path,)))
        base = self._history.resolve(base_ref)
        stored = self._store.rows()
        completion = self._completion(base)
        if why := completion.stranded(stored.get(path), entry):
            return Verdict.refused(Failure("row-without-base", (path, why)))
        renames = {} if base is None else self._history.changes_since(base).renames
        record = BaseRecord(self._history, self._committed, renames, base)
        recorded = record.held_row(completion, stored, path, entry)
        if recorded is None:
            return Verdict.refused(Failure("no-row", (path,)))
        loosened = self._policy.for_path(path).loosened(entry, recorded)
        if not loosened:
            return self._unloosened(path, recorded.absent, entry)
        rows = {**stored, path: entry}
        AuditedWrite(self._store, self._audit).save(
            rows,
            AuditRecord(
                verdict="relaxed",
                deltas={path: {m: [recorded[m], entry[m]] for m in loosened}},
                files_scored=len(current),
                files_regressed=1,
                source=source,
                commit=self._history.head(),
                reason=justify,
            ),
        )
        return Verdict.ok(f"relaxed {path}", written=(path,))

    def _unloosened(
        self, path: str, absent: frozenset[str], entry: dict[str, float]
    ) -> Verdict:
        """Say why nothing of ``path`` can be waived."""
        policy = self._policy.for_path(path)
        failing = [m for m in policy.regressed(entry, {}) if m in absent]
        if not failing:
            return Verdict.refused(Failure("nothing-to-relax", (path,)))
        named = f"{path}: {', '.join(failing)}"
        return Verdict.refused(Failure("relax-not-in-base", (named,)))

    def rebaseline(self, *, reason: str, source: str | None) -> Verdict:
        """Replace the source's rows; the audit names the reason and what changed.

        Reset the rows of the source tree to its current scores. A blank
        ``reason`` refuses once a baseline exists: the reason justifies what
        the reset discards, and a first baseline discards nothing. A module
        that fails to parse stops the reset before anything is written
        (``Measurement.complete``), so no row is lost to it. The row of a
        recorded file that is on disk but outside the source is kept as it is
        (see ``Coverage``); a row whose file is gone from disk is dropped. The
        audit carries each changed metric as ``[old, new]``, the
        files that gained and the files that lost, the rows that left, and the
        stripped ``reason``.
        """
        if self._store.exists() and not reason.strip():
            return Verdict.refused(Failure("blank-reason"))
        measured = self._source.measure().complete()
        current = measured.metrics()
        stored = self._store.rows()
        coverage = Coverage(stored, measured, self._source)
        kept = coverage.kept()
        rows = coverage.with_kept(stored, current)
        removed = tuple(sorted(stored.keys() - rows.keys()))
        changes = _RowChanges(self._policy, stored, current)
        AuditedWrite(self._store, self._audit).save(
            rows,
            AuditRecord(
                verdict="rebaseline",
                deltas=changes.deltas,
                files_scored=len(current),
                files_improved=changes.gained,
                files_regressed=changes.lost,
                removed=removed,
                reason=reason.strip() or None,
                source=source,
                commit=self._history.head(),
            ),
        )
        done = Verdict.ok("baseline reset", written=tuple(sorted(current)), kept=kept)
        return replace(done, removed=removed)


class RebaselineFiles(Operation):
    """Bless the named files: bounded, scoped, tool-computed and audited.

    A metric refuses the bless only when it fails its target AND is worse than
    the recorded row. Refusal is per file: a refused file is not written while
    every other named file that clears its gate is.
    """

    def run(
        self,
        paths: list[str],
        *,
        reason: str,
        source: str | None,
        base: BlessBase | None = None,
    ) -> Verdict:
        """Bless ``paths`` against the current scores.

        A file is judged against its in-tree row, with ``base`` against its row
        at the comparison base. A renamed file is judged by the row of its old
        path, which is dropped.
        """
        if not reason.strip():
            return Verdict.refused(Failure("blank-reason"))
        current = self._source.measure().complete().metrics()
        stored = self._store.rows()
        base = base or BlessBase.in_tree(self._history, stored)
        accepted, refused = self._partition(paths, current, base)
        if accepted:
            self._write(accepted, current, (stored, base), (reason, source))
        failures = (Failure("refused", tuple(refused)),) if refused else ()
        return Verdict(failures=failures, written=tuple(accepted))

    def _partition(
        self,
        paths: list[str],
        current: Rows,
        base: BlessBase,
    ) -> tuple[list[str], list[str]]:
        """Split ``paths`` into those that clear the gate and refusal messages."""
        accepted: list[str] = []
        refused: list[str] = []
        for requested in paths:
            path = self._source.key(requested)
            if path not in current:
                refused.append(f"{requested}: not found in scored tree")
                continue
            entry = current[path]
            policy = self._policy.for_path(path)
            if why := self._completion(base.ref).stranded(base.row(path), entry):
                refused.append(f"{requested}: {why}")
                continue
            old = self._judged_row(base, path, entry)
            if gated := policy.over_cap_and_regressed(entry, old):
                why = self._placed(old, policy.refusal(entry, gated))
                refused.append(f"{requested}: {why}")
            elif path not in accepted:
                accepted.append(path)
        return accepted, refused

    @staticmethod
    def _placed(old: CompletedRow | None, why: str) -> str:
        """Return ``why``, saying instead when the base tree has no such file."""
        if old is None or not old.absent:
            return why
        return (
            f"{', '.join(sorted(old.absent))} not in the base tree, so the target "
            "judges it: bring the file within the target"
        )

    def _judged_row(
        self, base: BlessBase, path: str, entry: dict[str, float]
    ) -> CompletedRow | None:
        """Return the row ``path`` is judged against, completed from the base."""
        record = BaseRecord(self._history, self._committed, base.renames, base.ref)
        completion = self._completion(base.ref)
        return record.held_row(completion, base.rows, path, entry)

    def _write(
        self,
        accepted: list[str],
        current: Rows,
        recorded: tuple[Rows, BlessBase],
        meta: tuple[str, str | None],
    ) -> None:
        stored, base = recorded
        rows = dict(stored)
        bless = _Bless()
        for path in accepted:
            judged = self._judged_row(base, path, current[path])
            row = base.row(path) or judged
            self._classify(path, current[path], (row, judged), bless)
            base.forget_predecessor(rows, path)
            rows[path] = current[path]
        reason, source = meta
        AuditedWrite(self._store, self._audit).save(
            rows,
            AuditRecord(
                verdict="rebaseline-files",
                deltas=bless.waived,
                files_scored=len(accepted),
                files_improved=len(bless.improved - bless.regressed),
                files_regressed=len(bless.regressed),
                reason=reason,
                source=source,
                commit=self._history.head(),
                extra=bless.extra(),
            ),
        )

    def _classify(
        self,
        path: str,
        entry: dict[str, float],
        rows: tuple[Mapping[str, float] | None, CompletedRow | None],
        bless: _Bless,
    ) -> None:
        """Sort ``path``'s changes against its recorded and judged rows.

        The judged row, completed from the base tree, says what is worse or
        better: a metric the recorded row lacks and the base tree already had
        is no waiver. A waived one is written as every added metric is, from
        ``0.0``.
        """
        recorded, judged = rows
        if recorded is None or judged is None:
            return
        policy = self._policy.for_path(path)
        worse, better = policy.changes(entry, judged)
        waived = {
            m: pair if m in recorded else [0.0, pair[1]] for m, pair in worse.items()
        }
        bless.record(path, waived, better)
        named = policy.neutral(entry, recorded)
        if neutral := {m: d for m, d in named.items() if m not in {*worse, *better}}:
            bless.neutral[path] = neutral
