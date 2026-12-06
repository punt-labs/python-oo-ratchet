"""The layers gate's files: the in-tree baseline and the audit log."""

from __future__ import annotations

import datetime
import logging
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.edges import EdgeBook, EdgeRecord

from .atomicfile import AtomicFile
from .edgeformats import EdgeAuditFormat, EdgeFormat

logger = logging.getLogger(__name__)


class JsonEdgeStore:
    """Read and write the baseline file; implements ``EdgeStore``.

    The file is read when the store is built: a corrupt file fails here. A write
    replaces the file atomically (a sibling temp file, then a rename).
    """

    _file: AtomicFile
    _book: EdgeBook

    def __new__(cls, path: Path) -> Self:
        """Open the baseline file at ``path`` and read it.

        Raises:
            StateError: The file is unreadable or is not a valid baseline.
        """
        self = super().__new__(cls)
        self._file = AtomicFile(path, "layers baseline file")
        text = self.snapshot()
        self._book = EdgeBook() if text is None else EdgeFormat.decode(text, str(path))
        return self

    @property
    def path(self) -> str:
        """Return the baseline file's path."""
        return str(self._file.path)

    def exists(self) -> bool:
        """Return whether the file is present."""
        return self._file.exists()

    def book(self) -> EdgeBook:
        """Return the recorded edges."""
        return self._book

    def snapshot(self) -> str | None:
        """Return the file text, or ``None`` when there is no file."""
        return self._file.text()

    def save(self, book: EdgeBook) -> None:
        """Write ``book`` sorted by source and refresh the in-memory view."""
        self._file.write(EdgeFormat.encode(book))
        self._book = book
        logger.info("Wrote layers baseline %s: %d edges", self.path, len(book.edges))

    def restore(self, text: str | None) -> None:
        """Put back what ``snapshot`` returned, deleting the file if there was none."""
        self._file.put(text)
        self._book = EdgeBook() if text is None else EdgeFormat.decode(text, self.path)


class EdgeAuditFile:
    """Append to the audit log under an exclusive lock; implements ``EdgeAudit``."""

    _file: AtomicFile

    def __new__(cls, path: Path) -> Self:
        """Bind the audit log at ``path``; nothing is read or created yet."""
        self = super().__new__(cls)
        self._file = AtomicFile(path, "layers audit log")
        return self

    def append(self, record: EdgeRecord) -> None:
        """Stamp ``record`` with the current time and add its line, or nothing.

        ``AtomicFile.append`` takes an exclusive lock and, if anything raises,
        cuts the file back to the length it had when the lock was taken: a
        concurrent writer's line is never cut, and a raise always means no line
        was added, which is what lets the caller put the previous baseline back.
        """
        now = datetime.datetime.now(datetime.UTC)
        line = EdgeAuditFormat.encode(record, now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        self._file.append(
            line.decode("utf-8"),
            lambda: logger.info(
                "Appended %s entry to layers audit %s", record.verdict, self._file.path
            ),
        )
