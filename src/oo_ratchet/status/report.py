"""Read each gate's baseline and audit log, and the goal; write nothing.

A missing file is reported as absent. A file that exists but cannot be read or
parsed raises ``StateError``: the status of a broken state file is never "none".
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.edgeformats import EdgeFormat
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.goalsettings import GoalSettings
from oo_ratchet.core.adapters.statefiles import (
    COUPLING_AUDIT,
    COUPLING_BASELINE,
    LAYERS_AUDIT,
    LAYERS_BASELINE,
    OO_AUDIT,
    OO_BASELINE,
    SUPPRESSION_AUDIT,
    SUPPRESSION_BASELINE,
    StateFile,
)
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.goal.measured import standings_of

if TYPE_CHECKING:
    from collections.abc import Callable

    from oo_ratchet.source_set import SourceSelection

_UNTAGGED = "update"
"""The action of an audit entry that names none: the suppressions log's entries."""


def _rows(loaded: object, label: str) -> int:
    """Return the row count of a per-file baseline: one row per file."""
    if not isinstance(loaded, dict):
        msg = f"{label} must map a file to its metrics"
        raise StateError(msg)
    return len(loaded)


def _total(loaded: object, label: str) -> int:
    """Return the suppressions baseline's total."""
    total = loaded.get("total") if isinstance(loaded, dict) else None
    if isinstance(total, bool) or not isinstance(total, int):
        msg = f"{label} has no integer total"
        raise StateError(msg)
    return total


def _edges(loaded: object, label: str) -> int:
    """Return the layers baseline's edge count."""
    return len(EdgeFormat.decode(json.dumps(loaded), label).edges)


@dataclass(frozen=True, slots=True)
class GateState:
    """One gate's state files and how its baseline is counted."""

    name: str
    baseline: StateFile
    audit: StateFile
    unit: str
    count: Callable[[object, str], int]


GATE_STATES = (
    GateState("oo", OO_BASELINE, OO_AUDIT, "rows", _rows),
    GateState("coupling", COUPLING_BASELINE, COUPLING_AUDIT, "rows", _rows),
    GateState("suppressions", SUPPRESSION_BASELINE, SUPPRESSION_AUDIT, "total", _total),
    GateState("layers", LAYERS_BASELINE, LAYERS_AUDIT, "edges", _edges),
)


@dataclass(frozen=True, slots=True)
class GateStatus:
    """What one gate has recorded: its baseline size and its last audit entry."""

    name: str
    unit: str
    baseline: int | None
    last_audit: dict[str, str] | None

    def as_json(self) -> dict[str, object]:
        """Return the gate's JSON entry."""
        return {
            "baseline": self.baseline,
            "unit": self.unit,
            "last_audit": self.last_audit,
        }

    def line(self) -> str:
        """Return the gate's text line."""
        return f"{self.name:<13}{self._baseline_text():<20}{self._audit_text()}"

    def _baseline_text(self) -> str:
        if self.baseline is None:
            return "baseline none"
        if self.unit == "total":
            return f"baseline total {self.baseline}"
        return f"baseline {self.baseline} {self.unit}"

    def _audit_text(self) -> str:
        if self.last_audit is None:
            return "last audit none"
        day = self.last_audit["ts"][:10]
        return f"last audit {day} {self.last_audit['action']}"


class StateReader:
    """Read the state files under one repository root."""

    _root: Path

    def __new__(cls, root: Path) -> Self:
        """Bind the repository ``root`` whose state directory is read."""
        self = super().__new__(cls)
        self._root = root
        return self

    @classmethod
    def of(cls, selection: SourceSelection) -> Self:
        """Return the reader of the repository holding ``selection``, else the cwd."""
        return cls(GitRepo.stateless(selection.anchor).project_root())

    def gate(self, state: GateState) -> GateStatus:
        """Return what ``state``'s gate has recorded; raises StateError if broken."""
        loaded = self._json(state.baseline)
        size = None if loaded is None else state.count(loaded, state.baseline.relative)
        return GateStatus(state.name, state.unit, size, self._last_audit(state.audit))

    def _text(self, file: StateFile) -> str | None:
        path = file.path(self._root)
        if not path.exists():
            return None
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"cannot read {file.relative}: {exc}"
            raise StateError(msg) from exc

    def _json(self, file: StateFile) -> object | None:
        text = self._text(file)
        return None if text is None else _parsed(text, file.relative)

    def _last_audit(self, file: StateFile) -> dict[str, str] | None:
        text = self._text(file)
        if text is None:
            return None
        entries = [_parsed(line, file.relative) for line in text.splitlines() if line]
        return _entry(entries[-1], file.relative) if entries else None


def _parsed(text: str, label: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        msg = f"unreadable {label}: {exc}"
        raise StateError(msg) from exc


def _entry(loaded: object, label: str) -> dict[str, str]:
    """Return an audit entry's timestamp and action."""
    ts = loaded.get("ts") if isinstance(loaded, dict) else None
    if not isinstance(ts, str):
        msg = f"the last entry of {label} has no ts"
        raise StateError(msg)
    action = loaded.get("verdict", _UNTAGGED) if isinstance(loaded, dict) else None
    return {"ts": ts, "action": str(action)}


@dataclass(frozen=True, slots=True)
class GoalStatus:
    """How many goal checks are declared and how many are met; None: none declared."""

    checks: int | None
    met: int

    @classmethod
    def of(cls, selection: SourceSelection) -> GoalStatus:
        """Measure the goal of ``selection`` as ``goal show`` does."""
        settings = GoalSettings(selection.layer_settings(parse=False).path)
        if not settings.declared():
            return cls(None, 0)
        standings = standings_of(settings.spec(), selection)
        return cls(len(standings.each), sum(s.met for s in standings.each))

    def as_json(self) -> dict[str, int] | None:
        """Return the goal's JSON entry; ``None`` when no goal is declared."""
        return None if self.checks is None else {"checks": self.checks, "met": self.met}

    def line(self) -> str:
        """Return the goal's text line."""
        if self.checks is None:
            return f"{'goal':<13}none declared"
        return f"{'goal':<13}{self.checks} checks, {self.met} met"


@dataclass(frozen=True, slots=True)
class Status:
    """The status of every gate and the goal."""

    gates: tuple[GateStatus, ...]
    goal: GoalStatus

    @classmethod
    def of(cls, selection: SourceSelection) -> Status:
        """Read the status of ``selection``; raises on a broken file or goal."""
        reader = StateReader.of(selection)
        gates = tuple(reader.gate(state) for state in GATE_STATES)
        return cls(gates, GoalStatus.of(selection))

    def as_json(self) -> dict[str, object]:
        """Return the one JSON object ``status --json`` prints."""
        return {
            "gates": {g.name: g.as_json() for g in self.gates},
            "goal": self.goal.as_json(),
        }

    def lines(self) -> list[str]:
        """Return the text report, one line per gate and one for the goal."""
        return [*(g.line() for g in self.gates), self.goal.line()]
