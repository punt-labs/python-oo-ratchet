"""The in-tree baseline file and the audit log file."""

from __future__ import annotations

import datetime
import logging
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Rows

from .atomicfile import AtomicFile
from .formats import AuditFormat, decode_baseline, encode_baseline

logger = logging.getLogger(__name__)


class JsonBaselineStore:
    """Read and write a baseline JSON file; implements ``BaselineStore``.

    Every read and write goes through the file's ``AtomicFile``.
    """

    _file: AtomicFile

    def __new__(cls, path: Path) -> Self:
        """Open the baseline store over the file at ``path``."""
        self = super().__new__(cls)
        self._file = AtomicFile(path, "baseline file")
        return self

    @property
    def path(self) -> Path:
        """Return the baseline file's path."""
        return self._file.path

    def exists(self) -> bool:
        """Return whether the file is present."""
        return self._file.exists()

    def rows(self) -> Rows:
        """Return the recorded rows, ``{}`` when there is no file."""
        text = self._file.text()
        if text is None:
            return {}
        return decode_baseline(text, str(self._file.path))

    def save(self, rows: Rows) -> None:
        """Replace the file whole, sorted by path; a failed save leaves it as it was."""
        self._file.write(encode_baseline(rows))
        logger.info("Wrote baseline %s: %d files", self._file.path, len(rows))

    def locked(self) -> AbstractContextManager[object]:
        """Hold the state directory's exclusive lock (see ``AtomicFile.locked``)."""
        return self._file.locked()

    def checkpoint(self) -> str | None:
        """Return the file's text, ``None`` when there is no file."""
        return self._file.text()

    def restore(self, checkpoint: object, /) -> None:
        """Write back the text ``checkpoint`` holds, or remove the file."""
        self._file.put(None if checkpoint is None else str(checkpoint))


class AuditFile:
    """Append to and read an audit log file; implements ``AuditSink``.

    An append that fails leaves the log at its previous length, so a torn or
    rolled-back line never stays in the trail.
    """

    _file: AtomicFile
    _form: type[AuditFormat]

    def __new__(cls, path: Path, form: type[AuditFormat] = AuditFormat) -> Self:
        """Open the audit log over ``path``, encoding records with ``form``."""
        self = super().__new__(cls)
        self._file = AtomicFile(path, "audit log")
        self._form = form
        return self

    @property
    def path(self) -> Path:
        """Return the audit log's path."""
        return self._file.path

    def append(self, record: AuditRecord) -> None:
        """Stamp ``record`` with the current time and add its line."""
        stamp = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._file.append(self._form.encode(record, stamp))
        logger.info("Appended %s entry to audit %s", record.verdict, self._file.path)

    def records(self) -> tuple[AuditRecord, ...]:
        """Return every record, oldest first; ``()`` when there is no file."""
        text = self._file.text()
        return () if text is None else self._decoded(text)

    def _decoded(self, text: str) -> tuple[AuditRecord, ...]:
        """Decode ``text``; a malformed line's error names this audit file."""
        try:
            return AuditFormat.decode(text)
        except StateError as exc:
            msg = f"{self._file.path}: {exc}"
            raise StateError(msg) from exc
