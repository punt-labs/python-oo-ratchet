"""Check: judge a change against the baseline committed at the merge base."""

from __future__ import annotations

import posixpath
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import CompletedRow, Measurement, Rows
from oo_ratchet.core.domain.verdicts import Failure, Review, Verdict

from .bases import Bases
from .completion import RowCompletion
from .operation import Operation
from .ports import History


def _outside(rows: Rows) -> list[str]:
    """Return the keys of the rows that name files outside the repository.

    No change ever touches such a file, so its row would pass unjudged.
    """
    keys = ((key, PurePosixPath(key)) for key in rows)
    return sorted(k for k, p in keys if p.is_absolute() or ".." in p.parts)


def _by_path(rows: Rows) -> Rows:
    """Key each row by its normalized path too; an exact key wins."""
    return {**{posixpath.normpath(k): v for k, v in rows.items()}, **rows}


@dataclass(frozen=True)
class _BaseComparison:
    """What the base commit holds for a file: its recorded row, else its scores.

    Only a file the base tree does not have is new. A missing row, an empty
    baseline or another spelling of the key never makes a file new.
    ``rows`` are keyed by normalized path.
    """

    history: History
    completion: RowCompletion
    base: str
    rows: Rows
    renames: dict[str, str] = field(default_factory=lambda: dict[str, str]())

    def row(self, path: str, current: Mapping[str, float]) -> CompletedRow | None:
        """Return what ``path`` is compared with, ``None`` for a new file.

        Raises:
            IncompleteScanError: the file at the base cannot be scored.
        """
        old = self.renames.get(path, path)
        recorded = self.rows.get(path)
        if recorded is None:
            recorded = self.rows.get(old)
        if recorded is None and self._had(path):
            return self.completion.unrecorded(path, current)
        return self.completion.complete(path, recorded, current)

    def _had(self, path: str) -> bool:
        """Return whether the base tree has the module ``path``, or its source."""
        old = self.renames.get(path)
        if old is None:
            return self.history.exists_at(self.base, path)
        # A module renamed from a file that was not one has no scores there.
        return old.endswith(".py")


class Check(Operation):
    """Compare touched files at HEAD against the base baseline.

    The comparison rows come from the base commit, never the in-tree file, so
    a change may improve code and lock in its own baseline in one commit.
    """

    def run(
        self,
        *,
        base_ref: str | None,
        require_base: bool,
        allow_no_improvement: bool = False,
        tripwire: bool = False,
    ) -> Verdict:
        """Return the verdict for the change from the base to the work tree.

        A module anywhere in the scan that did not parse stops the check
        before any verdict, a first adoption included.
        """
        self._source.measure().complete()
        outside = _outside(self._store.rows())
        if outside:
            return Verdict.refused(Failure("outside-row", tuple(outside)))
        bases = Bases(self._history, self._store)
        base = self._history.resolve(base_ref)
        if base is None:
            return bases.unresolved(require_base=require_base, base_ref=base_ref)
        base_rows = self._history.baseline_at(base)
        if base_rows is None:
            return bases.undocumented(tripwire=tripwire)
        if not base_rows and require_base:
            return Verdict.refused(Failure("base-empty"))
        return self._judge(base, base_rows, allow_no_improvement=allow_no_improvement)

    def _judge(
        self, base: str, recorded: Rows, *, allow_no_improvement: bool
    ) -> Verdict:
        base_rows = _by_path(recorded)
        diff = self._history.changes_since(base)
        measured = self._source.measure()
        touched_py = diff.python_files()
        current = measured.metrics()
        touched = sorted(touched_py & measured.paths)
        rewritten = self._rewritten(base_rows, measured, touched)
        if not touched:
            return self._untouched(rewritten, current)
        waivers = AuditRecord.waivers_since(
            self._audit.records(), self._history.audit_at(base)
        )
        stored = self._store.rows()
        comparison = _BaseComparison(
            self._history, self._completion(base), base, base_rows, diff.renames
        )
        review = Review(
            tuple(
                self._policy.for_path(p).review(
                    p,
                    current[p],
                    comparison.row(p, current[p]),
                    stored.get(p),
                    waivers,
                )
                for p in touched
            )
        )
        failures = self._integrity([*touched, *rewritten], current)
        return self._verdict(
            review, failures, allow_no_improvement=allow_no_improvement
        )

    def _rewritten(
        self, base_rows: Rows, measured: Measurement, touched: list[str]
    ) -> list[str]:
        """Rows the branch rewrote for files no longer in the diff (a revert)."""
        if not self._policy.lock_rows:
            return []
        changed = self._policy.changed_rows(self._store.rows(), base_rows)
        return sorted((changed & measured.paths) - set(touched))

    def _untouched(self, rewritten: list[str], current: Rows) -> Verdict:
        if not self._policy.lock_rows:
            return Verdict.ok("no scored Python files touched")
        stale = self._integrity(rewritten, current)
        if stale:
            return Verdict(failures=stale)
        return Verdict.ok("no Python files touched")

    def _integrity(self, paths: list[str], current: Rows) -> tuple[Failure, ...]:
        if not self._policy.lock_rows:
            return ()
        stored = self._store.rows()
        missing = [p for p in paths if p not in stored]
        stale = [
            p
            for p in paths
            if p in stored and not self._policy.locked(stored[p], current[p])
        ]
        found = (("missing-row", missing), ("stale-row", stale))
        return tuple(Failure(kind, tuple(ps)) for kind, ps in found if ps)

    def _verdict(
        self,
        review: Review,
        integrity: tuple[Failure, ...],
        *,
        allow_no_improvement: bool,
    ) -> Verdict:
        gated = self._policy.must_improve and not allow_no_improvement
        failures = (*integrity, *review.failures(gated=gated))
        note = (
            review.pass_note(waived=allow_no_improvement)
            if self._policy.must_improve
            else "no regressions"
        )
        return Verdict(failures=failures, note=note, review=review)
