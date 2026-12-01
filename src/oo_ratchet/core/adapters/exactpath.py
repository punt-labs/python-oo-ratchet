"""Whether a repository-relative path names a file on disk, by its exact name."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from .presence import Presence, PresenceError


class ExactPath:
    """Answer "is this file still there?" for a gate that may drop its row.

    ``Presence`` decides whether the path is there at all: only
    ``FileNotFoundError`` or ``NotADirectoryError`` mean absent, and any other
    error raises ``PresenceError``, so the gate fails as unreadable state and
    never reads a row as deleted. A path that is there must also appear,
    spelled exactly, in each parent's directory listing, so a file renamed only
    in case is gone under its old name on a case-insensitive file system.
    """

    @staticmethod
    def present(root: Path, relative: str) -> bool:
        """Return whether ``relative``, under ``root``, is on disk by that name."""
        if not Presence(root / relative).exists():
            return False
        directory = root
        for part in PurePosixPath(relative).parts:
            if part not in ExactPath._listing(directory):
                return False
            directory = directory / part
        return True

    @staticmethod
    def _listing(directory: Path) -> frozenset[str]:
        """Return the names in ``directory``; raise when it cannot be read."""
        try:
            with os.scandir(directory) as entries:
                return frozenset(entry.name for entry in entries)
        except OSError as exc:
            msg = f"cannot list {directory}: {exc.strerror or exc}"
            raise PresenceError(msg) from exc
