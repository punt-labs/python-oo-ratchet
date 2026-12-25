"""Reconcile: sweep the whole tree, adding improvements and pruning deletions."""

from __future__ import annotations

from oo_ratchet.core.domain.verdicts import Failure, Verdict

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
        """Sweep the tree; a regression is refused, as in an update.

        A source that leaves out a recorded file still on disk refuses, as
        ``Waive.rebaseline`` does: its row would be pruned as a deletion.
        """
        measured = self._source.measure().complete()
        renames = self._renames()
        if renames is None:
            return Verdict.refused(Failure("reconcile-no-base"))
        gap = Coverage(self._store.rows(), measured, self._source).gap()
        if gap is not None:
            return Verdict.refused(gap)
        plan = UpdatePlan.reconciling(measured, self._store.rows(), renames)
        return PlanApplier(self._policy, self._ports).apply(plan, source)

    def _renames(self) -> dict[str, str] | None:
        """Return the renames since the base, ``None`` when the base is needed."""
        base = self._history.resolve(None)
        if base is None:
            return None if self._store.exists() else {}
        return self._history.changes_since(base).renames
