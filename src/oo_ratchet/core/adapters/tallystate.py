"""A total-count gate's state: baseline, ceiling ledger and audit log."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self

from .gitrepo import GitRepo
from .statefiles import (
    SUPPRESSION_AUDIT,
    SUPPRESSION_BASELINE,
    SUPPRESSION_RELAX,
    StateFile,
    StateMigration,
)
from .tallyfiles import JsonLedger, JsonTallyStore, TallyAuditFile


@dataclass(frozen=True, slots=True)
class GateFiles:
    """A gate's three state files, in the state directory."""

    baseline: StateFile
    audit: StateFile
    ledger: StateFile
    SUPPRESSIONS: ClassVar[GateFiles]


GateFiles.SUPPRESSIONS = GateFiles(
    SUPPRESSION_BASELINE, SUPPRESSION_AUDIT, SUPPRESSION_RELAX
)


class TallyState:
    """Open a total-count gate's files under one repository root.

    Building it moves any legacy root file into the state directory.
    """

    _files: GateFiles
    _root: Path

    def __new__(cls, root: Path, files: GateFiles) -> Self:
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

    @staticmethod
    def history(start: Path, files: GateFiles) -> GitRepo:
        """Return the git adapter that reads these files at a commit."""
        return GitRepo(start, files.baseline, files.audit)

    def baseline(self) -> JsonTallyStore:
        """Return the baseline store."""
        return JsonTallyStore(self._files.baseline.path(self._root))

    def ledger(self) -> JsonLedger:
        """Return the ceiling ledger."""
        return JsonLedger(self._files.ledger.path(self._root))

    def audit(self) -> TallyAuditFile:
        """Return the audit log."""
        return TallyAuditFile(self._files.audit.path(self._root))
