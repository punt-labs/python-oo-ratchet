"""The ports of a gate that compares a total count, not per-file metrics."""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from oo_ratchet.core.domain.ledgers import Ledger
from oo_ratchet.core.domain.tallies import Tally, TallyRecord


class TallyHistory(Protocol):
    """The repository's past: the base, and the source counted at it."""

    def resolve(self, ref: str | None) -> str | None:
        """Return the comparison base: ``ref``, else the merge base of main."""
        ...

    def tally_at(self, ref: str) -> Tally | None:
        """Return a fresh count of the source as it was at ``ref``.

        ``None`` when the scanned source tree did not exist at ``ref``.
        """
        ...

    def adopted_at(self, ref: str) -> bool:
        """Return whether the scanned source tree exists at ``ref``."""
        ...

    def ledger_at(self, ref: str) -> Ledger | None:
        """Return the ceiling ledger committed at ``ref``, ``None`` if absent."""
        ...

    def head(self) -> str | None:
        """Return the abbreviated HEAD commit, ``None`` outside a repo."""
        ...


class TallyStore(Protocol):
    """The in-tree baseline: the counts last recorded."""

    @property
    def path(self) -> str:
        """Return where the baseline lives."""
        ...

    def exists(self) -> bool:
        """Return whether a baseline is present."""
        ...

    def total(self) -> int:
        """Return the recorded total, 0 when none is recorded."""
        ...

    def save(self, tally: Tally) -> None:
        """Replace the recorded counts."""
        ...

    def checkpoint(self) -> object:
        """Return the recorded state, absence included, for ``restore``."""
        ...

    def locked(self) -> AbstractContextManager[object]:
        """Hold the state directory's exclusive lock for the ``with`` block."""
        ...

    def restore(self, checkpoint: object, /) -> None:
        """Put the recorded state back as ``checkpoint`` captured it."""
        ...


class LedgerStore(Protocol):
    """The in-tree ceiling ledger."""

    @property
    def path(self) -> str:
        """Return where the ledger lives."""
        ...

    def ledger(self) -> Ledger:
        """Return the recorded ceilings."""
        ...

    def surviving(self, base: Ledger | None) -> Ledger:
        """Return the recorded ceilings the ``base`` ledger does not carry unchanged."""
        ...

    def with_ceiling(self, file: str, ceiling: int, justify: str) -> Ledger:
        """Return the ledger with ``file``'s ceiling set; nothing is written."""
        ...

    def save(self, ledger: Ledger) -> None:
        """Replace the recorded ceilings."""
        ...

    def checkpoint(self) -> object:
        """Return the recorded ceilings, absence included, for ``restore``."""
        ...

    def locked(self) -> AbstractContextManager[object]:
        """Hold the state directory's exclusive lock for the ``with`` block."""
        ...

    def restore(self, checkpoint: object, /) -> None:
        """Put the recorded ceilings back as ``checkpoint`` captured them."""
        ...


class TallyAudit(Protocol):
    """The append-only decision trail."""

    def append(self, record: TallyRecord) -> None:
        """Add one record."""
        ...


@dataclass(frozen=True, slots=True)
class TallyPorts:
    """The four ports a total-count gate's adapters fill."""

    history: TallyHistory
    store: TallyStore
    ledger: LedgerStore
    audit: TallyAudit
