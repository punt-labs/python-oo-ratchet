"""One gate state file: read it, and change it whole or not at all."""

from __future__ import annotations

import logging
import os
import stat
import sys
import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import StateError

from .presence import Presence

if sys.platform != "win32":
    import fcntl

logger = logging.getLogger(__name__)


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
        """Bind the file at ``path``; ``label`` names it in error messages."""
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

    @contextmanager
    def locked(self) -> Generator[None]:
        """Hold an exclusive lock on the file's directory for the ``with`` block.

        The directory is locked, not the file: a write replaces the file's
        inode, and no lock file is added to the directory. A missing directory
        (the first adoption) is created first. A directory that cannot be
        created, opened or locked is a ``StateWriteError``.
        """
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise self._unwritable(exc) from exc
        if sys.platform == "win32":
            yield
            return
        try:
            fd = os.open(self._path.parent, os.O_RDONLY)
        except OSError as exc:
            raise self._unwritable(exc) from exc
        try:
            self._lock(fd)
            yield
        finally:
            os.close(fd)

    def _lock(self, fd: int) -> None:
        """Take an exclusive ``flock`` on ``fd``.

        It is a no-op on win32, which has no ``fcntl``; there ``locked`` never
        opens the directory at all.
        """
        if sys.platform == "win32":
            return
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError as exc:
            raise self._unwritable(exc) from exc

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

    def write(self, content: str | bytes) -> None:
        """Replace the file whole with ``content``, creating its directory.

        Text is written as UTF-8; bytes are written as they are.
        """
        data = content.encode("utf-8") if isinstance(content, str) else content
        try:
            mode = self._mode()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(
                dir=self._path.parent, prefix=f".{self._path.name}."
            )
        except OSError as exc:
            raise self._unwritable(exc) from exc
        self._replace(fd, Path(name), data, mode)

    def append(self, text: str, then: Callable[[], object] = lambda: None) -> None:
        """Add ``text`` at the end, all or nothing, under an exclusive lock.

        The length to cut back to is read once the lock is held, so a line
        another writer finished first is never cut. ``then`` runs under the
        lock after the line is synced. If anything fails, ``then`` included,
        the file is cut back to that length.
        """
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
        except OSError as exc:
            raise self._unwritable(exc) from exc
        try:
            self._append_locked(fd, text.encode("utf-8"), then)
        finally:
            self._release(fd)

    def _release(self, fd: int) -> None:
        """Close ``fd``, logging a failure instead of raising it.

        By now the line is synced or cut back, so a failed close changes nothing
        on disk. Reporting it as a failed append would roll back a baseline
        whose audit line stays.
        """
        try:
            os.close(fd)
        except OSError as exc:
            logger.warning("Closing %s failed after the append: %s", self._path, exc)

    def _append_locked(self, fd: int, data: bytes, then: Callable[[], object]) -> None:
        self._lock(fd)
        try:
            before = os.fstat(fd).st_size
        except OSError as exc:
            raise self._unwritable(exc) from exc
        try:
            AtomicFile._write_all(fd, data)
            os.fsync(fd)
            then()
        except BaseException as exc:
            error = self._undo(exc, lambda: os.ftruncate(fd, before))
            if error is None:
                raise
            raise error from exc

    def _replace(self, fd: int, temporary: Path, data: bytes, mode: int) -> None:
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.chmod(mode)
            temporary.replace(self._path)
        except BaseException as exc:
            error = self._undo(exc, lambda: temporary.unlink(missing_ok=True))
            if error is None:
                raise
            raise error from exc

    def _undo(
        self, original: BaseException, cleanup: Callable[[], object]
    ) -> StateWriteError | None:
        """Run ``cleanup`` after ``original``; return the one error to raise.

        A failed cleanup is logged. A file system error becomes a
        ``StateWriteError`` naming both failures, for the caller to raise with
        ``original`` as its cause; for an interrupt it returns ``None`` and the
        caller raises the interrupt again as it was.
        """
        failed: OSError | None = None
        try:
            cleanup()
        except OSError as exc:
            failed = exc
            logger.error(
                "Cleaning up %s failed (%s) after the write failed (%s)",
                self._path,
                exc,
                original,
            )
        if not isinstance(original, OSError):
            return None
        return self._unwritable(original, failed)

    def _mode(self) -> int:
        """Return the target's mode, or the umask's default for a new file."""
        if self.exists():
            return stat.S_IMODE(self._path.stat().st_mode)
        # The umask can only be read by setting it. Closing it for that moment,
        # not opening it, means a file another thread creates meanwhile gets no
        # permissions instead of everyone's.
        mask = os.umask(0o777)
        os.umask(mask)
        return 0o666 & ~mask

    def _unwritable(
        self, exc: OSError, cleanup: OSError | None = None
    ) -> StateWriteError:
        message = f"cannot write {self._label} {self._path}: {exc.strerror or exc}"
        if cleanup is not None:
            message += f"; cleanup also failed: {cleanup.strerror or cleanup}"
        return StateWriteError(message)

    @staticmethod
    def _write_all(fd: int, data: bytes) -> None:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view) :]
