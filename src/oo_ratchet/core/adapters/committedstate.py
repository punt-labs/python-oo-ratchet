"""What a gate committed: its baseline and audit log, read at a ref."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Rows

from .formats import AuditFormat, decode_baseline

if TYPE_CHECKING:
    from .gitrepo import GitRepo
    from .statefiles import StateFile


class GitCommittedState:
    """Read a gate's two state files as a commit of the repository holds them.

    Outside a repository nothing was committed, so every read is absence.
    """

    _repo: GitRepo
    _baseline_file: StateFile
    _audit_file: StateFile

    def __new__(
        cls, repo: GitRepo, baseline_file: StateFile, audit_file: StateFile
    ) -> Self:
        """Read the files ``baseline_file`` and ``audit_file`` name from ``repo``."""
        self = super().__new__(cls)
        self._repo = repo
        self._baseline_file = baseline_file
        self._audit_file = audit_file
        return self

    def baseline_at(self, ref: str) -> Rows | None:
        """Return the baseline committed at ``ref``, ``None`` if it is absent."""
        state = self._baseline_file
        text = state.committed_at(self._repo, ref)
        if text is None:
            return None
        return decode_baseline(text, f"{ref}:{state.relative}")

    def adopted_at(self, ref: str) -> bool:
        """Return whether a baseline file is committed at ``ref``."""
        return self._baseline_file.committed_at(self._repo, ref) is not None

    def audit_at(self, ref: str) -> tuple[AuditRecord, ...] | None:
        """Return the audit records committed at ``ref``, ``None`` if absent."""
        text = self._audit_file.committed_at(self._repo, ref)
        try:
            return None if text is None else AuditFormat.decode(text)
        except StateError as exc:
            msg = f"audit log at {ref}: {exc}"
            raise StateError(msg) from exc
