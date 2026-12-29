"""The OO gate's state: its baseline and audit log in the state directory."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from .committedstate import GitCommittedState
from .gitrepo import GitRepo
from .jsonstore import AuditFile
from .oostore import OoBaselineStore
from .statefiles import OO_AUDIT, OO_BASELINE, StateMigration


class OoState:
    """Open the OO gate's files under one repository root.

    Building it moves any legacy root file into the state directory.
    """

    _root: Path

    def __new__(cls, root: Path) -> Self:
        """Bind to the repository ``root`` and move any legacy state file into place.

        Raises:
            StateError: a state directory is a link, a state file exists in both
                places, or a legacy file cannot be moved.
        """
        self = super().__new__(cls)
        self._root = root
        StateMigration(root).run()
        return self

    @property
    def root(self) -> Path:
        """Return the repository root the files live under."""
        return self._root

    @staticmethod
    def history(start: Path) -> GitRepo:
        """Return the git adapter for the repository holding ``start``."""
        return GitRepo(start)

    @staticmethod
    def committed(repo: GitRepo) -> GitCommittedState:
        """Return the reader of these files at a commit of ``repo``."""
        return GitCommittedState(repo, OO_BASELINE, OO_AUDIT)

    @property
    def baseline_path(self) -> Path:
        """Return the baseline file's path."""
        return OO_BASELINE.path(self._root)

    @property
    def audit_path(self) -> Path:
        """Return the audit log's path."""
        return OO_AUDIT.path(self._root)

    def baseline(self) -> OoBaselineStore:
        """Return the baseline store."""
        return OoBaselineStore(OO_BASELINE.path(self._root))

    def audit(self) -> AuditFile:
        """Return the audit log."""
        return AuditFile(OO_AUDIT.path(self._root))
