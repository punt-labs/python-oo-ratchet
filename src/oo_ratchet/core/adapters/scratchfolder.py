"""A temporary folder that one run holds, and that a later run can tell is abandoned."""

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path
from tempfile import mkdtemp
from typing import Self

if sys.platform != "win32":
    import fcntl

logger = logging.getLogger(__name__)

_PREFIX = "oo-scratch-"
_LOCK = ".oo-ratchet-run.lock"


class ScratchFolder:
    """One run's temporary folder, held by a lock on a file inside it.

    The kernel drops the lock when the run ends, however it ends. So a folder
    whose lock can be taken belongs to a run that was killed, and one without
    the lock file was not made by a run. Windows has no such lock: a folder
    there is never found abandoned.
    """

    _path: Path
    _lock: int | None

    def __new__(cls, path: Path, lock: int | None) -> Self:
        """Bind the folder at ``path``, held by the open file ``lock``."""
        self = super().__new__(cls)
        self._path = path
        self._lock = lock
        return self

    @classmethod
    def create(cls) -> Self:
        """Make a new folder and hold it."""
        path = Path(mkdtemp(prefix=_PREFIX)).resolve()
        return cls(path, cls._held(path / _LOCK, new=True))

    @classmethod
    def abandoned(cls, path: Path) -> Self | None:
        """Take over the folder at ``path`` if the run that made it is gone."""
        if not path.name.startswith(_PREFIX):
            return None
        lock = cls._held(path / _LOCK, new=False)
        return None if lock is None else cls(path, lock)

    @property
    def path(self) -> Path:
        """Return where the folder is."""
        return self._path

    def remove(self) -> None:
        """Delete the folder and let it go; a failure is logged, never raised."""
        try:
            shutil.rmtree(self._path)
        except OSError as exc:
            logger.warning(
                "could not remove the scratch directory %s: %s", self._path, exc
            )
        finally:
            self.release()

    def release(self) -> None:
        """Let the folder go as it is, for a later run to find abandoned."""
        if self._lock is not None:
            os.close(self._lock)
            self._lock = None

    @staticmethod
    def _held(file: Path, *, new: bool) -> int | None:
        """Open and lock ``file`` without waiting; ``None`` when it cannot be held.

        A file that was made but cannot be locked is removed again, so no later
        run takes this one for dead.
        """
        if sys.platform == "win32":
            return None
        try:
            lock = os.open(
                file, os.O_RDWR | os.O_NOFOLLOW | (os.O_CREAT if new else 0), 0o600
            )
        except OSError:
            return None
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(lock)
            if new:
                file.unlink(missing_ok=True)
            return None
        if os.fstat(lock).st_nlink == 0:  # another run removed the folder first
            os.close(lock)
            return None
        return lock
