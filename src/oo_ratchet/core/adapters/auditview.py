"""The audit history of a gate, as a table: the ``log`` view."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.parsed import is_table

from .presence import Presence


class AuditView:
    """Render an audit log file for a person.

    ``label`` names the gate in the errors, which say what was corrupt.
    """

    _path: Path
    _label: str

    def __new__(cls, path: Path, label: str) -> Self:
        """Bind the audit log at ``path``; ``label`` names the gate in errors."""
        self = super().__new__(cls)
        self._path = path
        self._label = label
        return self

    def lines(self) -> list[str]:
        """Return the history, one row per entry, oldest first."""
        if not Presence(self._path).exists():
            return ["No audit log found"]
        try:
            text = self._path.read_text()
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"unreadable {self._label} audit log {self._path}: {exc}"
            raise StateError(msg) from exc
        entries = [self._entry(raw) for raw in text.splitlines() if raw.strip()]
        entries.sort(key=self._stamp)
        return [self.HEAD, "-" * 74, *map(self._row, entries)]

    HEAD = (
        f"\n{'Timestamp':<22} {'Commit':<10} {'Scored':>7} "
        f"{'Improved':>9} {'Regressed':>10} {'Verdict':>12}"
    )
    """The column titles; a subclass with other columns replaces it and ``_row``."""

    def _entry(self, raw: str) -> dict[str, object]:
        try:
            entry = json.loads(raw)
        except ValueError as exc:  # JSONDecodeError, or an integer past the digit limit
            msg = f"corrupt {self._label} audit log {self._path}: {exc}"
            raise StateError(msg) from exc
        if not is_table(entry):
            msg = (
                f"corrupt {self._label} audit log {self._path}: entry is not an object"
            )
            raise StateError(msg)
        return entry

    @staticmethod
    def _stamp(entry: dict[str, object]) -> str:
        """Return the entry's time as a sort key; an entry without one sorts first.

        Every timestamp the gates write is UTC in one fixed form, so text order
        is time order. A merge joins two branches' rows end to end, so the
        file's order is not.
        """
        ts = entry.get("ts")
        return ts if isinstance(ts, str) else ""

    @staticmethod
    def _row(entry: dict[str, object]) -> str:
        commit = entry.get("commit") or "?"
        return (
            f"{entry.get('ts', '?')!s:<22} {commit!s:<10} "
            f"{entry.get('files_scored', 0)!s:>7} "
            f"{entry.get('files_improved', 0)!s:>9} "
            f"{entry.get('files_regressed', 0)!s:>10} "
            f"{entry.get('verdict', '?')!s:>12}"
        )
