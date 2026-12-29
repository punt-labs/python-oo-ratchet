"""What a gate committed: its baseline and audit log, read at a ref."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Rows

from .formats import AuditFormat, decode_baseline
from .gitrepo import GitRepo

if TYPE_CHECKING:
    from .statefiles import StateFile


class GateRepo(GitRepo):
    """The repository of a gate that commits state: ``History`` for that gate.

    A ``GitRepo`` that also knows the gate's two state files, so it can say
    what the gate recorded at a commit.
    """

    _baseline_file: StateFile
    _audit_file: StateFile

    def __new__(
        cls, start: Path, baseline_file: StateFile, audit_file: StateFile
    ) -> Self:
        """Find the repository holding ``start`` and name the gate's state files.

        Raises:
            IncompleteScanError: git refuses the repository for a reason other
                than "not a repository".
        """
        self = super().__new__(cls, start)
        self._baseline_file = baseline_file
        self._audit_file = audit_file
        return self

    def baseline_at(self, ref: str) -> Rows | None:
        """Return the baseline committed at ``ref``, ``None`` if it is absent."""
        state = self._baseline_file
        if self.root is None:
            return None
        text = state.committed_at(self, ref)
        if text is None:
            return None
        return decode_baseline(text, f"{ref}:{state.relative}")

    def adopted_at(self, ref: str) -> bool:
        """Return whether a baseline file is committed at ``ref``."""
        state = self._baseline_file
        return self.root is not None and state.committed_at(self, ref) is not None

    def audit_at(self, ref: str) -> tuple[AuditRecord, ...] | None:
        """Return the audit records committed at ``ref``, ``None`` if absent."""
        if self.root is None:
            return None
        text = self._audit_file.committed_at(self, ref)
        try:
            return None if text is None else AuditFormat.decode(text)
        except StateError as exc:
            msg = f"audit log at {ref}: {exc}"
            raise StateError(msg) from exc
