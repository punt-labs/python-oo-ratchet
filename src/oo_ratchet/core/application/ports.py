"""The ports: what the operations need from the outside world."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

from oo_ratchet.core.domain.changes import Diff
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Measurement, Rows


class History(Protocol):
    """The repository's past: the base, its trees and the changes since."""

    def resolve(self, ref: str | None) -> str | None:
        """Return the comparison base: ``ref``, else the merge base of main."""
        ...

    def exists_at(self, ref: str, path: str) -> bool:
        """Return whether the tree at ``ref`` has ``path``."""
        ...

    def binding_commits(self, base: str) -> tuple[str, ...]:
        """Return the commits whose files the branch did not add."""
        ...

    def changes_since(self, base: str) -> Diff:
        """Return the files changed from ``base`` to the work tree."""
        ...

    def head(self) -> str | None:
        """Return the abbreviated HEAD commit, ``None`` outside a repo."""
        ...


class CommittedState(Protocol):
    """The state a gate committed, as a commit holds it."""

    def baseline_at(self, ref: str) -> Rows | None:
        """Return the baseline committed at ``ref``, ``None`` if absent."""
        ...

    def adopted_at(self, ref: str) -> bool:
        """Return whether the gate's recorded state exists at ``ref``."""
        ...

    def audit_at(self, ref: str) -> tuple[AuditRecord, ...] | None:
        """Return the audit records committed at ``ref``, ``None`` if absent."""
        ...


class BaselineStore(Protocol):
    """The in-tree baseline: rows of metric values per file."""

    @property
    def path(self) -> object:
        """Return where the baseline lives."""
        ...

    def exists(self) -> bool:
        """Return whether a baseline is present."""
        ...

    def rows(self) -> Rows:
        """Return the recorded rows."""
        ...

    def save(self, rows: Rows) -> None:
        """Replace the recorded rows."""
        ...

    def checkpoint(self) -> object:
        """Return the recorded state, absence included, for ``restore``."""
        ...

    def locked(self) -> AbstractContextManager[object]:
        """Hold the state directory's exclusive lock for the ``with`` block."""
        ...

    def restore(self, checkpoint: object, /) -> None:
        """Put the recorded state back as ``checkpoint`` captured it."""
        ...


class AuditSink(Protocol):
    """The append-only decision trail."""

    def append(self, record: AuditRecord) -> None:
        """Add one record."""
        ...

    def records(self) -> tuple[AuditRecord, ...]:
        """Return every record, oldest first."""
        ...


class BaseTree(Protocol):
    """The source as it stood at a commit, scored by the gate's own scorer."""

    def scores_at(self, ref: str) -> Measurement:
        """Return the scores at ``ref``, a renamed file under its current path."""
        ...


class SourceReader(BaseTree, Protocol):
    """The source selection: what a scan finds in it, now and at a commit."""

    def measure(self) -> Measurement:
        """Score every file of the selection."""
        ...

    def exists(self, path: str) -> bool:
        """Return whether ``path`` is on disk."""
        ...

    def retains(self, path: str) -> bool:
        """Return whether a whole-source write leaves the row of ``path`` alone.

        It does when ``path`` lies outside the source the scan was given, or
        is still on disk.
        """
        ...

    def key(self, requested: str) -> str:
        """Return the scored-file key a caller's spelling of a path names."""
        ...


class ArchiveRepo(Protocol):
    """The Git operations needed to materialize a historical source selection."""

    @property
    def root(self) -> Path | None:
        """Return the repository root, or ``None`` outside a repository."""

    def archive_paths(self, ref: str, paths: Sequence[str], dest: Path) -> None:
        """Write ``paths`` as they were at ``ref`` into ``dest``."""

    def run(self, args: list[str]) -> str | None:
        """Run one git command; return its stdout, or ``None`` on failure."""
