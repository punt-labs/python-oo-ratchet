"""A per-file metric gate's state: its baseline and audit log in the state directory."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self

from .committedstate import GitCommittedState
from .couplingformats import CouplingAuditFormat
from .gitrepo import GitRepo
from .jsonstore import AuditFile, JsonBaselineStore
from .statefiles import (
    COUPLING_AUDIT,
    COUPLING_BASELINE,
    StateFile,
    StateMigration,
)


@dataclass(frozen=True, slots=True)
class MetricFiles:
    """A gate's two state files, in the state directory."""

    baseline: StateFile
    audit: StateFile
    COUPLING: ClassVar[MetricFiles]


MetricFiles.COUPLING = MetricFiles(COUPLING_BASELINE, COUPLING_AUDIT)


class MetricState:
    """Open a per-file metric gate's files under one repository root.

    Building it moves any legacy root file into the state directory.
    """

    _files: MetricFiles
    _root: Path

    def __new__(cls, root: Path, files: MetricFiles) -> Self:
        """Bind to the repository ``root`` and move any legacy state file into place.

        Raises:
            StateError: a state directory is a link, a state file exists in both
                places, or a legacy file cannot be moved.
        """
        self = super().__new__(cls)
        self._files = files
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

    def committed(self, repo: GitRepo) -> GitCommittedState:
        """Return the reader of these files at a commit of ``repo``."""
        return GitCommittedState(repo, self._files.baseline, self._files.audit)

    @property
    def baseline_path(self) -> Path:
        """Return the baseline file's path."""
        return self._files.baseline.path(self._root)

    @property
    def audit_path(self) -> Path:
        """Return the audit log's path."""
        return self._files.audit.path(self._root)

    def baseline(self) -> JsonBaselineStore:
        """Return the baseline store."""
        return JsonBaselineStore(self._files.baseline.path(self._root))

    def audit(self) -> AuditFile:
        """Return the audit log, in the coupling gate's record format."""
        return AuditFile(self._files.audit.path(self._root), CouplingAuditFormat)
