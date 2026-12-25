"""The total-count gate's files: baseline, ceiling ledger and audit log."""

from __future__ import annotations

import datetime
import logging
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.ledgers import Ceiling, Ledger
from oo_ratchet.core.domain.tallies import Tally, TallyRecord

from .atomicfile import AtomicFile
from .tallyformats import (
    decode_ledger,
    decode_tally,
    encode_ledger,
    encode_tally,
    encode_tally_audit,
    tally_total,
)

logger = logging.getLogger(__name__)


def _now(fmt: str) -> str:
    return datetime.datetime.now(datetime.UTC).strftime(fmt)


class JsonTallyStore:
    """Read and write the baseline file; implements ``TallyStore``.

    The file is read when the store is built: a corrupt file fails here. Every
    read and write goes through the file's ``AtomicFile``.
    """

    _file: AtomicFile
    _entries: dict[str, object]

    def __new__(cls, path: Path) -> Self:
        """Open the baseline at ``path`` and read it.

        Raises:
            StateError: the file is unreadable or malformed.
        """
        self = super().__new__(cls)
        self._file = AtomicFile(path, "suppression baseline file")
        self._entries = self._load()
        return self

    @property
    def path(self) -> str:
        """Return the baseline file's path."""
        return str(self._file.path)

    def exists(self) -> bool:
        """Return whether the file is present."""
        return self._file.exists()

    def total(self) -> int:
        """Return the recorded total, 0 when there is no file."""
        return tally_total(self._entries)

    def save(self, tally: Tally) -> None:
        """Replace the file with ``tally``'s counts."""
        text = encode_tally(tally, _now("%Y-%m-%dT%H:%M:%SZ"))
        self._file.write(text)
        self._entries = decode_tally(text, self.path)
        logger.info("Wrote suppression baseline %s: %d total", self.path, tally.total)

    def locked(self) -> AbstractContextManager[object]:
        """Hold the state directory's exclusive lock (see ``AtomicFile.locked``)."""
        return self._file.locked()

    def checkpoint(self) -> str | None:
        """Return the file's text, ``None`` when there is no file."""
        return self._file.text()

    def restore(self, checkpoint: object, /) -> None:
        """Write back the text ``checkpoint`` holds, or remove the file."""
        self._file.put(None if checkpoint is None else str(checkpoint))
        self._entries = self._load()

    def _load(self) -> dict[str, object]:
        text = self._file.text()
        if text is None:
            return {}
        return decode_tally(text, self.path)


class JsonLedger:
    """Read and write the ceiling ledger file; implements ``LedgerStore``.

    Every read and write goes through the file's ``AtomicFile``.
    """

    _file: AtomicFile
    _ledger: Ledger

    def __new__(cls, path: Path) -> Self:
        """Open the ledger at ``path`` and read it.

        Raises:
            StateError: the file is unreadable or malformed.
        """
        self = super().__new__(cls)
        self._file = AtomicFile(path, "suppression relax ledger")
        self._ledger = self._load()
        return self

    @property
    def path(self) -> str:
        """Return the ledger file's path."""
        return str(self._file.path)

    def ledger(self) -> Ledger:
        """Return the recorded ceilings."""
        return self._ledger

    def surviving(self, base: Ledger | None) -> Ledger:
        """Return the recorded ceilings the ``base`` ledger does not carry unchanged."""
        return self._ledger.surviving(base)

    def with_ceiling(self, file: str, ceiling: int, justify: str) -> Ledger:
        """Return the ledger with ``file``'s ceiling set now; nothing is written."""
        stamp = _now("%Y-%m-%dT%H:%M:%S.%fZ")
        entry = Ceiling(file, ceiling, justify, stamp)
        return Ledger({**self._ledger.entries, file: entry})

    def save(self, ledger: Ledger) -> None:
        """Replace the file with ``ledger``; a failed save leaves it as it was."""
        self._file.write(encode_ledger(ledger))
        self._ledger = ledger
        logger.info("Wrote suppression relaxations %s", self.path)

    def locked(self) -> AbstractContextManager[object]:
        """Hold the state directory's exclusive lock (see ``AtomicFile.locked``)."""
        return self._file.locked()

    def checkpoint(self) -> str | None:
        """Return the file's text, ``None`` when there is no file."""
        return self._file.text()

    def restore(self, checkpoint: object, /) -> None:
        """Write back the text ``checkpoint`` holds, or remove the file."""
        self._file.put(None if checkpoint is None else str(checkpoint))
        self._ledger = self._load()

    def _load(self) -> Ledger:
        text = self._file.text()
        if text is None:
            return Ledger()
        return decode_ledger(text, self.path)


class TallyAuditFile:
    """Append to the audit log; implements ``TallyAudit``."""

    _file: AtomicFile

    def __new__(cls, path: Path) -> Self:
        """Open the audit log at ``path``."""
        self = super().__new__(cls)
        self._file = AtomicFile(path, "suppression audit log")
        return self

    def append(self, record: TallyRecord) -> None:
        """Stamp ``record`` with the current time and add its line.

        An append that fails leaves the log at its previous length.
        """
        line = encode_tally_audit(record, _now("%Y-%m-%dT%H:%M:%SZ"))
        self._file.append(line)
        logger.info("Appended %s entry to suppression audit", record.kind)
