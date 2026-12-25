"""Read each gate's baseline and audit log, and the goal; write nothing.

Each gate's files are read under the root that gate uses: ``oo``, ``coupling``
and ``suppressions`` take the repository of the working directory (else the
working directory), ``layers`` the repository holding the source. Each file is
decoded by the gate's own decoder, so status refuses what the gate refuses;
the suppressions gate's relax ledger is decoded too, though nothing of it is
shown. Only a file that is not there is absent: one that exists but cannot be
opened or parsed raises ``StateError``, so a broken state file is never "none".
A file an older version kept in the repository root is read where it is and
named in the report; status never moves it. The layout checks a gate run makes
before it moves those files (``StateMigration.check``) apply here too.
"""

from __future__ import annotations

import json
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.core.adapters.edgeformats import decode_edges
from oo_ratchet.core.adapters.formats import AuditFormat, decode_baseline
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
    SUPPRESSION_RELAX,
    StateFile,
    StateMigration,
)
from oo_ratchet.core.adapters.tallyformats import (
    decode_ledger,
    decode_tally,
    tally_total,
)
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.parsed import is_table
from oo_ratchet.goal.measured import standings_of

if TYPE_CHECKING:
    from collections.abc import Callable

    from oo_ratchet.source_set import SourceSelection

_UNTAGGED = "update"
"""The action of an audit entry that names none: the suppressions log's entries."""


def _action(verdict: object) -> str:
    """Return an audit entry's action: its verdict when a non-empty string."""
    return verdict if isinstance(verdict, str) and verdict else _UNTAGGED


def _rows(text: str, label: str) -> int:
    """Return the row count of a per-file baseline, as the oo gate decodes it."""
    return len(decode_baseline(text, label))


def _total(text: str, label: str) -> int:
    """Return the suppressions baseline's total, as the suppressions gate reads it."""
    return tally_total(decode_tally(text, label))


def _edges(text: str, label: str) -> int:
    """Return the layers baseline's edge count, as the layers gate decodes it."""
    return len(decode_edges(text, label).edges)


_Entry = tuple[object, object]
"""An audit entry's ``ts`` and ``verdict``, as the entry holds them."""


def _decoded(text: str) -> _Entry | None:
    """Return the newest entry of an audit the gate decodes (oo, coupling)."""
    return _newest([(r.ts, r.verdict) for r in AuditFormat.decode(text)])


def _listed(text: str) -> _Entry | None:
    """Return the newest entry of an audit only ``log`` reads (suppressions, layers).

    Those gates never decode their audit; ``log`` takes any JSON object per
    line, so status refuses only what ``log`` refuses.
    """
    entries = [_object(raw) for raw in text.splitlines() if raw.strip()]
    return _newest([(entry.get("ts"), entry.get("verdict")) for entry in entries])


def _newest(entries: list[_Entry]) -> _Entry | None:
    """Return the entry ``log`` prints last: the latest time, the later line on a tie.

    A merge joins two branches' rows end to end, so the last line of the file
    is not the newest entry. An entry without a time counts as the oldest.
    """
    newest: _Entry | None = None
    for entry in entries:
        if newest is None or _stamp(entry) >= _stamp(newest):
            newest = entry
    return newest


def _stamp(entry: _Entry) -> str:
    """Return the entry's time as a sort key; text order is time order."""
    return entry[0] if isinstance(entry[0], str) else ""


def _object(raw: str) -> dict[str, object]:
    """Return one audit line as ``log`` reads it: a JSON object, else StateError."""
    try:
        entry: object = json.loads(raw)
    except ValueError as exc:  # JSONDecodeError, or an integer past the digit limit
        msg = f"malformed audit entry {raw!r}: {exc}"
        raise StateError(msg) from exc
    if not is_table(entry):
        msg = f"audit entry is not an object: {raw!r}"
        raise StateError(msg)
    return entry


def _ledger(text: str, label: str) -> object:
    """Decode the suppressions relax ledger as the suppressions gate loads it."""
    return decode_ledger(text, label)


def _cwd_root(_selection: SourceSelection) -> Path | None:
    """Return the root of oo, coupling and suppressions: the cwd's repository.

    Outside a repository it is the working directory, as those gates take it.
    """
    return GitRepo.stateless(Path.cwd()).project_root()


def _source_root(selection: SourceSelection) -> Path | None:
    """Return the root of layers: the repository holding the source.

    ``None`` outside a repository, where the layers gate refuses to run and so
    has no state.
    """
    return GitRepo.stateless(selection.start_dir or Path.cwd()).root


_Checked = tuple[StateFile, "Callable[[str, str], object]"]
"""A state file status shows nothing of, and the decoder that must accept it."""


@dataclass(frozen=True, slots=True)
class GateState:
    """One gate's state files, its root, how its baseline is counted and read.

    ``checked`` holds the gate's other state files: each is decoded as the gate
    decodes it, so a broken one fails status, and nothing of it is shown.
    """

    name: str
    baseline: StateFile
    audit: StateFile
    unit: str
    count: Callable[[str, str], int]
    last: Callable[[str], _Entry | None]
    root: Callable[[SourceSelection], Path | None] = _cwd_root
    checked: tuple[_Checked, ...] = ()


_GATE_STATES = (
    GateState("oo", OO_BASELINE, OO_AUDIT, "rows", _rows, _decoded),
    GateState("coupling", COUPLING_BASELINE, COUPLING_AUDIT, "rows", _rows, _decoded),
    GateState(
        "suppressions",
        SUPPRESSION_BASELINE,
        SUPPRESSION_AUDIT,
        "total",
        _total,
        _listed,
        checked=((SUPPRESSION_RELAX, _ledger),),
    ),
    GateState(
        "layers", LAYERS_BASELINE, LAYERS_AUDIT, "edges", _edges, _listed, _source_root
    ),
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
        return {"ts": ts if isinstance(ts, str) else None, "action": _action(verdict)}


@dataclass(frozen=True, slots=True)
class GateStatus:
    """What one gate has recorded: its baseline size and its last audit entry.

    ``baseline_legacy`` and ``audit_legacy`` name a file read from its legacy
    place in the repository root, ``None`` when it was read from the state
    directory or is absent; ``checked_legacy`` names each of the gate's other
    state files (the suppressions relax ledger) read from its legacy place.
    """

    name: str
    unit: str
    baseline: int | None
    last_audit: dict[str, str | None] | None
    baseline_legacy: str | None = None
    audit_legacy: str | None = None
    checked_legacy: tuple[str, ...] = ()

    def as_json(self) -> dict[str, object]:
        """Return the gate's JSON entry."""
        named = (self.baseline_legacy, self.audit_legacy, *self.checked_legacy)
        legacy = [f for f in named if f]
        return {
            "baseline": self.baseline,
            "unit": self.unit,
            "last_audit": self.last_audit,
            "legacy": legacy,
        }

    def line(self) -> str:
        """Return the gate's text line."""
        others = "".join(self._legacy(name) for name in self.checked_legacy)
        text = f"{self.name:<13}{self._baseline_text():<19} {self._audit_text()}"
        return text + others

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
            return "last audit none" + self._legacy(self.audit_legacy)
        day = (self.last_audit["ts"] or "?")[:10]
        text = f"last audit {day} {self.last_audit['action']}"
        return text + self._legacy(self.audit_legacy)


@dataclass(frozen=True, slots=True)
class StateReader:
    """Read the state files under one repository ``root``."""

    root: Path

    @classmethod
    def at(cls, root: Path) -> StateReader:
        """Return the reader of the state files under ``root``.

        Raises StateError for a layout a gate run refuses: a linked state
        directory, or a file both in the root and in the state directory.
        """
        StateMigration(root).check()
        return cls(root)

    def gate(self, state: GateState) -> GateStatus:
        """Return what ``state``'s gate has recorded; raises StateError if broken."""
        checked_legacy = self._check(state.checked)
        baseline = self._read(state.baseline)
        audit = self._read(state.audit)
        return GateStatus(
            state.name,
            state.unit,
            None if baseline is None else state.count(baseline.text, baseline.label),
            None if audit is None else audit.last_audit(state.last),
            None if baseline is None else baseline.legacy,
            None if audit is None else audit.legacy,
            checked_legacy,
        )

    def _check(self, checked: tuple[_Checked, ...]) -> tuple[str, ...]:
        """Decode each file that is there; return those read from a legacy place.

        Raises StateError on a broken one.
        """
        legacy: list[str] = []
        for file, decode in checked:
            other = self._read(file)
            if other is not None:
                decode(other.text, other.label)
                legacy.extend([other.legacy] if other.legacy else [])
        return tuple(legacy)

    def _read(self, file: StateFile) -> _StateText | None:
        """Return the file from the state directory, else from its legacy place."""
        text = self._opened(file.path(self.root), file.relative)
        if text is not None:
            return _StateText(text, file.relative, None)
        text = self._opened(file.legacy_path(self.root), file.legacy)
        return None if text is None else _StateText(text, file.legacy, file.legacy)

    @staticmethod
    def _opened(path: Path, label: str) -> str | None:
        """Return the text at ``path``; None only when nothing is there at all.

        A path with a directory entry must lead to a regular file, checked
        before any open: a dangling link, a FIFO (which would block the open),
        a directory or a device raises StateError naming the file.
        """
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        except OSError as exc:
            msg = f"cannot read {label}: {exc}"
            raise StateError(msg) from exc
        return StateReader._regular_text(path, label)

    @staticmethod
    def _regular_text(path: Path, label: str) -> str:
        """Return the text of the regular file ``path`` leads to, else StateError."""
        try:
            if not stat.S_ISREG(path.stat().st_mode):
                msg = f"cannot read {label}: not a regular file"
                raise StateError(msg)
            return path.read_text(encoding="utf-8")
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
        advisor table, so a goal ``goal show`` refuses is refused here. Only a
        missing ``[tool.oo-ratchet.goal]`` table is no goal; an empty one is
        sent through the same validation and refused.
        """
        settings = GoalSettings(selection.layer_settings(parse=False).path)
        if not settings.present():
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
        """Read the status of ``selection``; raises on a broken file or goal.

        Each gate is read under the root it uses; a gate with no root (layers
        outside a repository) has recorded nothing.
        """
        readers: dict[Path, StateReader] = {}
        gates = tuple(cls._gate(state, selection, readers) for state in _GATE_STATES)
        return cls(gates, GoalStatus.of(selection))

    @staticmethod
    def _gate(
        state: GateState, selection: SourceSelection, readers: dict[Path, StateReader]
    ) -> GateStatus:
        """Return ``state``'s status, opening one reader per root."""
        root = state.root(selection)
        if root is None:
            return GateStatus(state.name, state.unit, None, None)
        if root not in readers:
            readers[root] = StateReader.at(root)
        return readers[root].gate(state)

    def as_json(self) -> dict[str, object]:
        """Return the one JSON object ``status --json`` prints."""
        return {
            "gates": {g.name: g.as_json() for g in self.gates},
            "goal": self.goal.as_json(),
        }

    def lines(self) -> list[str]:
        """Return the text report, one line per gate and one for the goal."""
        return [*(g.line() for g in self.gates), self.goal.line()]
