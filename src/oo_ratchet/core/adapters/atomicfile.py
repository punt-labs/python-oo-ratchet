"""One gate state file: read it, and change it whole or not at all."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import StateError

from .presence import Presence


class StateWriteError(StateError, OSError):
    """A state file could not be written; the gate reports it as unreadable state.

    It is an ``OSError`` too, so a caller that catches the file system's error
    still catches this one.
    """


class AtomicFile:
    """The one owner of a state file's reads and writes.

    ``text`` asks ``Presence`` whether the file is there and turns any read or
    decode failure into ``StateError``. ``write`` puts the new text in a
    temporary file in the same directory, flushes and syncs it, gives it the
    target's mode (or the umask's default for a new file), then renames it over
    the target: a failed write leaves the previous file byte-identical.
    ``append`` adds text to the end and, if anything fails, cuts the file back
    to its previous length. Text is UTF-8 and line endings are kept as written,
    so a restore is byte-identical. A write that fails raises
    ``StateWriteError``. ``label`` names the file in an error.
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
            return self._path.read_text(encoding="utf-8", newline="")
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"unreadable {self._label} {self._path}: {exc}"
            raise StateError(msg) from exc

    def put(self, text: str | None) -> None:
        """Replace the file with ``text``, or remove it when ``text`` is ``None``."""
        if text is not None:
            self.write(text)
            return
        try:
            self._path.unlink(missing_ok=True)
        except OSError as exc:
            raise self._unwritable(exc) from exc

    def write(self, text: str) -> None:
        """Replace the file whole with ``text``, creating its directory."""
        try:
            mode = self._mode()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(
                dir=self._path.parent, prefix=f".{self._path.name}."
            )
        except OSError as exc:
            raise self._unwritable(exc) from exc
        self._replace(fd, Path(name), text, mode)

    def append(self, text: str) -> None:
        """Add ``text`` at the end; on any failure, cut back to the old length."""
        try:
            size = self._path.stat().st_size if self.exists() else 0
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
        except OSError as exc:
            raise self._unwritable(exc) from exc
        try:
            AtomicFile._write_all(fd, text.encode("utf-8"))
            os.fsync(fd)
        except BaseException as exc:
            os.ftruncate(fd, size)
            os.close(fd)
            if isinstance(exc, OSError):
                raise self._unwritable(exc) from exc
            raise
        os.close(fd)

    def _replace(self, fd: int, temporary: Path, text: str, mode: int) -> None:
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.chmod(mode)
            temporary.replace(self._path)
        except BaseException as exc:
            temporary.unlink(missing_ok=True)
            if isinstance(exc, OSError):
                raise self._unwritable(exc) from exc
            raise

    def _mode(self) -> int:
        """Return the target's mode, or the umask's default for a new file."""
        if self.exists():
            return stat.S_IMODE(self._path.stat().st_mode)
        mask = os.umask(0)
        os.umask(mask)
        return 0o666 & ~mask

    def _unwritable(self, exc: OSError) -> StateWriteError:
        reason = exc.strerror or str(exc)
        return StateWriteError(f"cannot write {self._label} {self._path}: {reason}")

    @staticmethod
    def _write_all(fd: int, data: bytes) -> None:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view) :]
