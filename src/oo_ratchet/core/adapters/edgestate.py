"""The layers gate's state: its baseline and audit log in the state directory."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from .edgefiles import EdgeAuditFile, JsonEdgeStore
from .gitrepo import GitRepo
from .statefiles import LAYERS_AUDIT, LAYERS_BASELINE, StateFile, StateMigration


class EdgeState:
    """Open the layers gate's files under one repository root.

    Building it moves any legacy root file into the state directory.
    """

    BASELINE = LAYERS_BASELINE
    AUDIT = LAYERS_AUDIT

    _root: Path

    def __new__(cls, root: Path) -> Self:
        """Bind the repository ``root`` and migrate its legacy state files.

        Raises:
            StateError: A state file exists in both places, or the state
                directory is a link.
        """
        self = super().__new__(cls)
        self._root = root
        StateMigration(root).run()
        return self

    @classmethod
    def history(cls, start: Path) -> GitRepo:
        """Return the git adapter that reads these files at a commit."""
        return GitRepo(start, cls.BASELINE, cls.AUDIT)

    @property
    def baseline_file(self) -> StateFile:
        """Return the baseline's state file, as it is named at any commit."""
        return self.BASELINE

    def baseline(self) -> JsonEdgeStore:
        """Return the baseline store."""
        return JsonEdgeStore(self.BASELINE.path(self._root))

    def audit(self) -> EdgeAuditFile:
        """Return the audit log."""
        return EdgeAuditFile(self.AUDIT.path(self._root))
