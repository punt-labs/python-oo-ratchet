"""Where each gate keeps its state: ``.punt-labs/oo-ratchet/``, never the root.

The Punt Labs repository layout standard (PLD-1) puts a tool's shared data under
``.punt-labs/<tool>/``. Every gate names its files here, once. Versions before
this one kept them in the repository root (``.oo-baseline.json`` and the like);
``StateMigration`` moves those files on the next run and ``StateFile`` finds them
at an older commit, so a repository changes layout without a special command.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Self

from oo_ratchet.core.domain.errors import StateError

from .presence import Presence

logger = logging.getLogger(__name__)

STATE_DIR = ".punt-labs/oo-ratchet"


class _Committed(Protocol):
    """What a state file needs of a repository: a file's text at a commit."""

    def show(self, ref: str, path: str) -> str | None:
        """Return ``path`` as committed at ``ref``, ``None`` when it is absent."""
        ...


@dataclass(frozen=True, slots=True)
class StateFile:
    """One state file: its name in the state directory, and its legacy root path."""

    name: str
    legacy: str

    @property
    def relative(self) -> str:
        """Return the file's path from the repository root, with forward slashes."""
        return f"{STATE_DIR}/{self.name}"

    def path(self, root: Path) -> Path:
        """Return the file's path under the repository ``root``."""
        return root / self.relative

    def legacy_path(self, root: Path) -> Path:
        """Return where an older version kept the file, in the repository root."""
        return root / self.legacy

    def committed_at(self, repository: _Committed, ref: str) -> str | None:
        """Return the file as committed at ``ref``, wherever that commit kept it.

        A commit made before the state directory held the file in the repository
        root, so the legacy name answers when the new path is absent.
        """
        text = repository.show(ref, self.relative)
        return text if text is not None else repository.show(ref, self.legacy)

    def prepare(self, root: Path) -> Path:
        """Create the state directory for the file and return the file's path."""
        file = self.path(root)
        file.parent.mkdir(parents=True, exist_ok=True)
        return file


OO_BASELINE = StateFile("oo-baseline.json", ".oo-baseline.json")
OO_AUDIT = StateFile("oo-audit.jsonl", ".oo-audit.jsonl")
COUPLING_BASELINE = StateFile("coupling-baseline.json", ".oo-coupling-baseline.json")
COUPLING_AUDIT = StateFile("coupling-audit.jsonl", ".oo-coupling-audit.jsonl")
SUPPRESSION_BASELINE = StateFile(
    "suppression-baseline.json", ".suppression-baseline.json"
)
SUPPRESSION_AUDIT = StateFile("suppression-audit.jsonl", ".suppression-audit.jsonl")
SUPPRESSION_RELAX = StateFile("suppression-relax.json", ".suppression-relax.json")
LAYERS_BASELINE = StateFile("layers-baseline.json", ".oo-layers-baseline.json")
LAYERS_AUDIT = StateFile("layers-audit.jsonl", ".oo-layers-audit.jsonl")

_EVERY_FILE = (
    OO_BASELINE,
    OO_AUDIT,
    COUPLING_BASELINE,
    COUPLING_AUDIT,
    SUPPRESSION_BASELINE,
    SUPPRESSION_AUDIT,
    SUPPRESSION_RELAX,
    LAYERS_BASELINE,
    LAYERS_AUDIT,
)


class StateMigration:
    """Prepare the state directory and move every gate's legacy root files into it.

    Every gate run does all nine files, so one run moves a repository's whole
    legacy layout. The state directory must be a real directory: a symbolic
    link for ``.punt-labs`` or ``.punt-labs/oo-ratchet`` would send writes out of
    the repository, so it is refused. Nothing moves when no legacy file exists.
    A file that exists in both places is an error that names both and moves
    nothing, because the standard leaves reconciling two copies to a person.
    """

    _root: Path
    _files: Sequence[StateFile]

    def __new__(cls, root: Path, files: Sequence[StateFile] = _EVERY_FILE) -> Self:
        """Bind to ``root`` and the state ``files`` to manage; default every file."""
        self = super().__new__(cls)
        self._root = root
        self._files = files
        return self

    def legacy_files(self) -> list[StateFile]:
        """Return the state files still at their legacy root path; move nothing."""
        return [f for f in self._files if Presence(f.legacy_path(self._root)).is_file()]

    def check(self) -> list[StateFile]:
        """Refuse a linked state directory or a clash; return the legacy files.

        Moves nothing: ``status`` reads the layout through this check, so it
        refuses exactly what a gate run would refuse.
        """
        self._refuse_links()
        pending = self.legacy_files()
        for file in pending:
            if Presence(file.path(self._root)).exists():
                msg = (
                    f"state file in two places: {file.legacy} and {file.relative}; "
                    "keep one and remove the other"
                )
                raise StateError(msg)
        return pending

    def run(self) -> None:
        """Refuse a linked state directory; move each legacy file; refuse a clash."""
        for file in self.check():
            self._move(self._root, file)

    def _refuse_links(self) -> None:
        for part in (self._root / ".punt-labs", self._root / STATE_DIR):
            if part.is_symlink():
                msg = (
                    f"{part.relative_to(self._root)} is a symbolic link; the state "
                    "directory must be a real directory inside the repository"
                )
                raise StateError(msg)

    @staticmethod
    def _move(root: Path, file: StateFile) -> None:
        try:
            target = file.prepare(root)
            file.legacy_path(root).replace(target)
        except OSError as exc:
            msg = f"cannot move {file.legacy} to {file.relative}: {exc}"
            raise StateError(msg) from exc
        logger.warning(
            "Moved %s to %s; commit the moved file", file.legacy, file.relative
        )
