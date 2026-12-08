"""Read each gate's baseline and audit log, and the goal; write nothing.

Each file is decoded by the gate's own decoder, so status refuses what the gate
refuses. Only a file that is not there is absent: one that exists but cannot be
opened or parsed raises ``StateError``, so a broken state file is never "none".
A file an older version kept in the repository root is read where it is and
named in the report; status never moves it. The layout checks a gate run makes
before it moves those files (``StateMigration.check``) apply here too.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from oo_ratchet.core.adapters.edgeformats import EdgeFormat
from oo_ratchet.core.adapters.formats import AuditFormat, BaselineFormat
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.goalpost import GoalPost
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
    StateMigration,
)
from oo_ratchet.core.adapters.tallyformats import TallyFormat
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.parsed import is_table
from oo_ratchet.goal.measured import standings_of

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from oo_ratchet.source_set import SourceSelection

_UNTAGGED = "update"
"""The action of an audit entry that names none: the suppressions log's entries."""


def _rows(text: str, label: str) -> int:
    """Return the row count of a per-file baseline, as the oo gate decodes it."""
    return len(BaselineFormat.decode(text, label))


def _total(text: str, label: str) -> int:
    """Return the suppressions baseline's total, as the suppressions gate reads it."""
    return TallyFormat.total(TallyFormat.decode(text, label))


def _edges(text: str, label: str) -> int:
    """Return the layers baseline's edge count, as the layers gate decodes it."""
    return len(EdgeFormat.decode(text, label).edges)


_Entry = tuple[object, object]
"""An audit entry's ``ts`` and ``verdict``, as the entry holds them."""


def _decoded(text: str) -> _Entry | None:
    """Return the last entry of an audit the gate decodes (oo, coupling)."""
    records = AuditFormat.decode(text)
    return None if not records else (records[-1].ts, records[-1].verdict)


def _listed(text: str) -> _Entry | None:
    """Return the last entry of an audit only ``log`` reads (suppressions, layers).

    Those gates never decode their audit; ``log`` takes any JSON object per
    line, so status refuses only what ``log`` refuses.
    """
    last: dict[str, object] | None = None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        try:
            entry: object = json.loads(raw)
        except json.JSONDecodeError as exc:
            msg = f"malformed audit entry {raw!r}: {exc}"
            raise StateError(msg) from exc
        if not is_table(entry):
            msg = f"audit entry is not an object: {raw!r}"
            raise StateError(msg)
        last = entry
    return None if last is None else (last.get("ts"), last.get("verdict"))


@dataclass(frozen=True, slots=True)
class GateState:
    """One gate's state files, how its baseline is counted and its audit read."""

    name: str
    baseline: StateFile
    audit: StateFile
    unit: str
    count: Callable[[str, str], int]
    last: Callable[[str], _Entry | None]


GATE_STATES = (
    GateState("oo", OO_BASELINE, OO_AUDIT, "rows", _rows, _decoded),
    GateState("coupling", COUPLING_BASELINE, COUPLING_AUDIT, "rows", _rows, _decoded),
    GateState(
        "suppressions",
        SUPPRESSION_BASELINE,
        SUPPRESSION_AUDIT,
        "total",
        _total,
        _listed,
    ),
    GateState("layers", LAYERS_BASELINE, LAYERS_AUDIT, "edges", _edges, _listed),
)


@dataclass(frozen=True, slots=True)
class _StateText:
    """A state file's text, and its legacy root name when it was read there."""

    text: str
    label: str
    legacy: str | None

    def last_audit(
        self, last: Callable[[str], _Entry | None]
    ) -> dict[str, str | None] | None:
        """Return the last audit entry's ``ts`` and action; None for an empty log.

        A ``ts`` that is not a string is ``None``, shown as ``?`` as ``log``
        shows it; a verdict that is not a string is ``update``.
        """
        try:
            entry = last(self.text)
        except StateError as exc:
            msg = f"{self.label}: {exc}"
            raise StateError(msg) from exc
        if entry is None:
            return None
        ts, verdict = entry
        return {
            "ts": ts if isinstance(ts, str) else None,
            "action": verdict if isinstance(verdict, str) and verdict else _UNTAGGED,
        }


@dataclass(frozen=True, slots=True)
class GateStatus:
    """What one gate has recorded: its baseline size and its last audit entry.

    ``baseline_legacy`` and ``audit_legacy`` name a file read from its legacy
    place in the repository root, ``None`` when it was read from the state
    directory or is absent.
    """

    name: str
    unit: str
    baseline: int | None
    last_audit: dict[str, str | None] | None
    baseline_legacy: str | None = None
    audit_legacy: str | None = None

    def as_json(self) -> dict[str, object]:
        """Return the gate's JSON entry."""
        legacy = [f for f in (self.baseline_legacy, self.audit_legacy) if f]
        return {
            "baseline": self.baseline,
            "unit": self.unit,
            "last_audit": self.last_audit,
            "legacy": legacy,
        }

    def line(self) -> str:
        """Return the gate's text line."""
        return f"{self.name:<13}{self._baseline_text():<19} {self._audit_text()}"

    @staticmethod
    def _legacy(name: str | None) -> str:
        return "" if name is None else f" (legacy {name})"

    def _baseline_text(self) -> str:
        if self.baseline is None:
            return "baseline none"
        if self.unit == "total":
            text = f"baseline total {self.baseline}"
        else:
            text = f"baseline {self.baseline} {self.unit}"
        return text + self._legacy(self.baseline_legacy)

    def _audit_text(self) -> str:
        if self.last_audit is None:
            return "last audit none"
        day = (self.last_audit["ts"] or "?")[:10]
        text = f"last audit {day} {self.last_audit['action']}"
        return text + self._legacy(self.audit_legacy)


@dataclass(frozen=True, slots=True)
class StateReader:
    """Read the state files under one repository ``root``."""

    root: Path

    @classmethod
    def of(cls, selection: SourceSelection) -> StateReader:
        """Return the reader of the repository holding ``selection``, else the cwd.

        Raises StateError for a layout a gate run refuses: a linked state
        directory, or a file both in the root and in the state directory.
        """
        root = GitRepo.stateless(selection.anchor).project_root()
        StateMigration(root).check()
        return cls(root)

    def gate(self, state: GateState) -> GateStatus:
        """Return what ``state``'s gate has recorded; raises StateError if broken."""
        baseline = self._read(state.baseline)
        audit = self._read(state.audit)
        return GateStatus(
            state.name,
            state.unit,
            None if baseline is None else state.count(baseline.text, baseline.label),
            None if audit is None else audit.last_audit(state.last),
            None if baseline is None else baseline.legacy,
            None if audit is None else audit.legacy,
        )

    def _read(self, file: StateFile) -> _StateText | None:
        """Return the file from the state directory, else from its legacy place."""
        text = self._opened(file.path(self.root), file.relative)
        if text is not None:
            return _StateText(text, file.relative, None)
        text = self._opened(file.legacy_path(self.root), file.legacy)
        return None if text is None else _StateText(text, file.legacy, file.legacy)

    @staticmethod
    def _opened(path: Path, label: str) -> str | None:
        """Return the text at ``path``; None only when the file is not there."""
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as exc:
            msg = f"cannot read {label}: {exc}"
            raise StateError(msg) from exc


@dataclass(frozen=True, slots=True)
class GoalStatus:
    """How many goal checks are declared and how many are met; None: none declared."""

    checks: int | None
    met: int

    @classmethod
    def of(cls, selection: SourceSelection) -> GoalStatus:
        """Measure the goal of ``selection`` as ``goal show`` does.

        The goal is loaded through ``GoalPost``, which also validates the
        advisor table, so a goal ``goal show`` refuses is refused here.
        """
        settings = GoalSettings(selection.layer_settings(parse=False).path)
        if not settings.declared():
            return cls(None, 0)
        standings = standings_of(GoalPost(selection).spec(), selection)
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
