"""One gate state file: read it as unreadable-or-absent, replace it whole."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import StateError

from .presence import Presence


class AtomicFile:
    """The one owner of a state file's reads and writes.

    ``text`` asks ``Presence`` whether the file is there (a path the file
    system will not answer for raises ``PresenceError``) and turns any read or
    decode failure into ``StateError``. ``write`` puts the new text in a
    temporary file in the same directory, flushes and syncs it, then renames
    it over the target (``os.replace``): a write, sync or rename that fails
    leaves the previous file byte-identical and removes the temporary file.
    ``label`` names the file in an error, as in "unreadable baseline file".
    """

    _path: Path
    _label: str

    def __new__(cls, path: Path, label: str) -> Self:
        self = super().__new__(cls)
        self._path = path
        self._label = label
        return self

    @property
    def path(self) -> Path:
        """Return the file's path."""
        return self._path

    def exists(self) -> bool:
        """Return whether the file is there."""
        return Presence(self._path).exists()

    def text(self) -> str | None:
        """Return the file's text, ``None`` when it is absent."""
        if not self.exists():
            return None
        try:
            return self._path.read_text()
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"unreadable {self._label} {self._path}: {exc}"
            raise StateError(msg) from exc

    def put(self, text: str | None) -> None:
        """Replace the file with ``text``, or remove it when ``text`` is ``None``."""
        if text is None:
            self._path.unlink(missing_ok=True)
        else:
            self.write(text)

    def write(self, text: str) -> None:
        """Replace the file whole with ``text``, creating its directory."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(
            dir=self._path.parent, prefix=f".{self._path.name}."
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            Path(name).replace(self._path)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
