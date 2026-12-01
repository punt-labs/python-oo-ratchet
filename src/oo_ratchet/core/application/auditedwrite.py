"""A baseline write and its audit line, applied together or not at all."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol, Self

if sys.platform != "win32":
    import fcntl

logger = logging.getLogger(__name__)


class Restorable[T](Protocol):
    """A recorded baseline that can be put back exactly as it was.

    ``checkpoint`` captures the recorded state, absence included; ``restore``
    returns the store to it. The metric gates' rows and the suppression gate's
    counts are different values, so the write is generic over ``T``.
    """

    @property
    def path(self) -> object:
        """Return where the baseline lives, for the log."""
        ...

    def save(self, value: T, /) -> None:
        """Replace the recorded state with ``value``."""
        ...

    def checkpoint(self) -> object:
        """Return the recorded state, to hand back to ``restore``."""
        ...

    def restore(self, checkpoint: object, /) -> None:
        """Put the recorded state back as ``checkpoint`` captured it."""
        ...


class Appendable[R](Protocol):
    """An append-only audit trail."""

    def append(self, record: R, /) -> None:
        """Add one record."""
        ...


class AuditedWrite[T, R]:
    """Replace the baseline and append the audit line that explains it.

    A baseline that changed without its audit line would loosen the gate with
    no trail. The baseline is saved first; when the save fails nothing is
    appended, and when the append fails the previous baseline is put back (a
    first baseline is removed) and the error is raised again. If putting it
    back fails too, the baseline is left without its audit entry: that is
    logged as an error, and the append's error is raised with the restore's
    error as its cause.
    """

    _store: Restorable[T]
    _audit: Appendable[R]

    def __new__(cls, store: Restorable[T], audit: Appendable[R]) -> Self:
        self = super().__new__(cls)
        self._store = store
        self._audit = audit
        return self

    def save(self, value: T, record: R) -> None:
        """Write ``value`` and append ``record``; undo the write if the append fails."""
        with self._locked():
            checkpoint = self._store.checkpoint()
            self._store.save(value)
            try:
                self._audit.append(record)
            except BaseException as original:
                self._undo(checkpoint, original)
                raise

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """Hold an exclusive lock across the whole write, rollback included.

        The baseline is replaced on every save, so its own inode cannot carry
        the lock; a sibling ``.lock`` file is never replaced and serializes
        writers across processes.
        """
        if sys.platform == "win32":
            yield
            return
        lock_path = Path(f"{self._store.path}.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o666)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _undo(self, checkpoint: object, original: BaseException) -> None:
        try:
            self._store.restore(checkpoint)
        except BaseException as restore_error:
            logger.error(
                "The baseline at %s was left without its audit entry: "
                "restoring it failed (%s) after the audit line failed (%s)",
                self._store.path,
                restore_error,
                original,
            )
            raise original from restore_error
