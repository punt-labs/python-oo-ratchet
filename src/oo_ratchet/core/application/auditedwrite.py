"""A baseline write and its audit line, applied together or not at all."""

from __future__ import annotations

import logging
from contextlib import AbstractContextManager
from typing import Protocol, Self

logger = logging.getLogger(__name__)


class StateLock(Protocol):
    """The exclusive, cross-process lock on one gate's state directory."""

    def locked(self) -> AbstractContextManager[object]:
        """Hold the state directory's exclusive lock for the ``with`` block."""
        ...


class Restorable[T](StateLock, Protocol):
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

    The store's ``StateLock`` is held from the checkpoint to the end, so a
    second writer waits: a rollback can never put back a checkpoint over
    another writer's completed change.
    """

    _store: Restorable[T]
    _audit: Appendable[R]

    def __new__(cls, store: Restorable[T], audit: Appendable[R]) -> Self:
        """Build a writer that saves to ``store`` and appends to ``audit``."""
        self = super().__new__(cls)
        self._store = store
        self._audit = audit
        return self

    def save(self, value: T, record: R) -> None:
        """Write ``value`` and append ``record``; undo the write if the append fails."""
        with self._store.locked():
            checkpoint = self._store.checkpoint()
            self._store.save(value)
            try:
                self._audit.append(record)
            except BaseException as original:
                self._undo(checkpoint, original)
                raise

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
