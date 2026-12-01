"""A baseline write and its audit line, applied together or not at all."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.records import AuditRecord
    from oo_ratchet.core.domain.scores import Rows

    from .ports import AuditSink, BaselineStore


class AuditedWrite:
    """Replace the baseline rows and append the audit line that explains them.

    A baseline that changed without its audit line would loosen the gate with
    no trail, so when the audit line cannot be written the previous rows are
    put back (a first baseline is removed) and the error is raised again.
    """

    _store: BaselineStore
    _audit: AuditSink

    def __new__(cls, store: BaselineStore, audit: AuditSink) -> Self:
        self = super().__new__(cls)
        self._store = store
        self._audit = audit
        return self

    def save(self, rows: Rows, record: AuditRecord) -> None:
        """Write ``rows`` and append ``record``; undo the write if the append fails."""
        existed = self._store.exists()
        previous = self._store.rows()
        self._store.save(rows)
        try:
            self._audit.append(record)
        except BaseException:
            if existed:
                self._store.save(previous)
            else:
                self._store.discard()
            raise
