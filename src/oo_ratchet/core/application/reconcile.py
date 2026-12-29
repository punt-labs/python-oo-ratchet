"""Reconcile: sweep the source, adding improvements and pruning deletions."""

from __future__ import annotations

from dataclasses import replace

from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .baserecord import BaseRecord
from .coverage import Coverage
from .operation import Operation
from .update import PlanApplier, UpdatePlan


class Reconcile(Operation):
    """Write every scored file's row and drop the rows of deleted files.

    The merge-base diff supplies the rename map, so a renamed module is
    compared against its predecessor's row and the old key is not pruned as a
    false deletion. Without a base there is no rename provenance: a repository
    that has a baseline refuses, and only first adoption bootstraps the tree.
    """

    def run(self, *, source: str | None) -> Verdict:
        """Sweep the source; a regression is refused, as in an update.

        As in an update, a file is compared with its in-tree row, or else with
        the base's row of it, which for a file of the base tree with no recorded
        row is its scores there. Nothing is refused for a file the branch added.

        The row of a recorded file outside the source is kept, as
        ``Waive.rebaseline`` keeps it, and the verdict names those rows. A
        file that moved into the source from outside it is not one of them:
        its old row is what the moved file is compared with, and then goes.
        """
        measured = self._source.measure().complete()
        renames = self._renames()
        if renames is None:
            return Verdict.refused(Failure("reconcile-no-base"))
        stored = self._store.rows()
        moved = {old for new, old in renames.items() if new in measured.paths}
        kept = Coverage(stored, measured, self._source).kept()
        outside = tuple(path for path in kept if path not in moved)
        base = self._history.resolve(None)
        record = BaseRecord(self._history, self._committed, renames, base)
        plan = UpdatePlan.reconciling(
            measured, {p: r for p, r in stored.items() if p not in outside}, record
        )
        verdict = PlanApplier(self._policy, self._ports).apply(plan, source)
        return replace(verdict, kept=outside)

    def _renames(self) -> dict[str, str] | None:
        """Return the renames since the base, ``None`` when the base is needed."""
        base = self._history.resolve(None)
        if base is None:
            return None if self._store.exists() else {}
        return self._history.changes_since(base).renames
