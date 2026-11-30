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

logger = logging.getLogger(__name__)

STATE_DIR = ".punt-labs/oo-ratchet"


def _refuse_symlinked_state_dir(root: Path) -> None:
    """Raise ``StateError`` when a component of the state directory is a symlink."""
    current = root
    for part in STATE_DIR.split("/"):
        current = current / part
        if current.is_symlink():
            msg = f"refusing to use state path {current}: it is a symbolic link"
            raise StateError(msg)


class Committed(Protocol):
    """What a state file needs of a repository: a file's text at a commit."""

    def show(self, ref: str, path: str) -> str | None:
        """Return ``path`` as committed at ``ref``, ``None`` when it is absent."""
        ...


@dataclass(frozen=True, slots=True)
class StateFile:
    """One state file: its name in the state directory, and where it used to be."""

    name: str
    legacy: str

    @property
    def relative(self) -> str:
        """Return the file's path from the repository root, with forward slashes."""
        return f"{STATE_DIR}/{self.name}"

    def path(self, root: Path) -> Path:
        """Return the file's path under the repository ``root``.

        Refuses a state directory whose components are symlinks, so a checkout
        cannot redirect reads or writes outside the repository.
        """
        _refuse_symlinked_state_dir(root)
        return root / self.relative

    def legacy_path(self, root: Path) -> Path:
        """Return where an older version kept the file, in the repository root."""
        return root / self.legacy

    def committed_at(self, repository: Committed, ref: str) -> str | None:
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


class StateMigration:
    """Move a gate's legacy root files into the state directory.

    Nothing happens when no legacy file exists. A file that exists in both places
    is an error that names both and moves nothing, because the standard leaves
    reconciling two copies to a person.
    """

    _root: Path
    _files: Sequence[StateFile]

    def __new__(cls, root: Path, files: Sequence[StateFile]) -> Self:
        self = super().__new__(cls)
        self._root = root
        self._files = files
        return self

    def run(self) -> None:
        """Move each legacy file that has no counterpart; refuse a clash."""
        pending = [f for f in self._files if f.legacy_path(self._root).is_file()]
        if not pending:
            return
        for file in pending:
            if file.path(self._root).exists():
                msg = (
                    f"state file in two places: {file.legacy} and {file.relative}; "
                    "keep one and remove the other"
                )
                raise StateError(msg)
        for file in pending:
            self._move(file)

    def _move(self, file: StateFile) -> None:
        try:
            target = file.prepare(self._root)
            file.legacy_path(self._root).replace(target)
        except OSError as exc:
            msg = f"cannot move {file.legacy} to {file.relative}: {exc}"
            raise StateError(msg) from exc
        logger.warning(
            "Moved %s to %s; commit the moved file", file.legacy, file.relative
        )
