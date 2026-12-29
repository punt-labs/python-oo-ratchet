"""What each file should hold after ``enable`` or ``disable``.

Pure rules: a plan is given what the files hold now and returns what they should
hold, or raises why it refuses. Reading, locking and writing are the caller's.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .importline import ImportLine
from .scope import DISABLED, OPT_OUT, Scope

type Edits = dict[str, bytes | None]
"""Each path to hold these bytes, or to be removed (``None``)."""


class RefusedError(ValueError):
    """The plan cannot be carried out; the message says why."""


@dataclass(frozen=True, slots=True)
class Present:
    """What the files a plan reads hold now."""

    contents: Mapping[str, bytes | None]
    """The bytes at each of the plan's ``reads``, ``None`` for no file."""
    opted_out: bool
    """Whether there is an entry at the opt-out's path, a link included."""
    host_linked: bool
    """Whether the scope's host file is a symbolic link."""


@dataclass(frozen=True, slots=True)
class EnablePlan:
    """``enable`` at one scope, depositing ``guide``.

    A guide already there is kept unless ``refresh``. At local scope in a
    project-enabled repository the project's files already cover the checkout:
    only a local ``disabled`` marker is removed. ``clear_opt_out`` lifts the
    project's opt-out, at project scope only.
    """

    guide: bytes
    scope: Scope
    refresh: bool = False
    clear_opt_out: bool = False

    @property
    def reads(self) -> tuple[str, ...]:
        """Return the paths ``edits`` needs the contents of."""
        own = (self.scope.guide, self.scope.marker, self.scope.host)
        return (*own, Scope.PROJECT.marker)

    def edits(self, present: Present) -> Edits:
        """Return what each file should hold, in the order to change them.

        Raises:
            RefusedError: the project opted out, or ``clear_opt_out`` is not at
                project scope.
            ImportLineError: the host file cannot take the import line.
        """
        _require_project(self.scope, "--clear-opt-out", asked=self.clear_opt_out)
        edits = self._opt_out(opted_out=present.opted_out)
        project = self.scope is Scope.PROJECT
        if project or present.contents[Scope.PROJECT.marker] is None:
            edits.update(self._deposit(present.contents))
        if not project:
            edits[DISABLED] = None
        return edits

    def _opt_out(self, *, opted_out: bool) -> Edits:
        """Lift the opt-out when asked; otherwise one that exists refuses."""
        if self.clear_opt_out:
            return {OPT_OUT: None}
        if opted_out:
            msg = (
                f"{OPT_OUT} exists: this project keeps oo-ratchet off. To lift "
                "it, run oo-ratchet enable --scope project --clear-opt-out"
            )
            raise RefusedError(msg)
        return {}

    def _deposit(self, held: Mapping[str, bytes | None]) -> Edits:
        """Return the scope's guide, marker and host file."""
        kept = None if self.refresh else held[self.scope.guide]
        line = ImportLine(self.scope.line)
        return {
            self.scope.guide: self.guide if kept is None else kept,
            self.scope.marker: held[self.scope.marker] or b"",
            self.scope.host: line.added(held[self.scope.host] or b""),
        }


@dataclass(frozen=True, slots=True)
class DisablePlan:
    """``disable`` at one scope; guides and state stay.

    At local scope in a project-enabled repository a ``disabled`` marker records
    that the checkout is off. ``opt_out`` also records, at project scope only,
    that the project keeps oo-ratchet off.
    """

    scope: Scope
    opt_out: bool = False

    @property
    def reads(self) -> tuple[str, ...]:
        """Return the paths ``edits`` needs the contents of."""
        return (self.scope.host, Scope.PROJECT.marker, OPT_OUT)

    def edits(self, present: Present) -> Edits:
        """Return what each file should hold, in the order to change them.

        A host file left empty is removed, unless it is a symbolic link, which
        is kept and its target emptied.

        Raises:
            RefusedError: ``opt_out`` is not at project scope.
        """
        _require_project(self.scope, "--opt-out", asked=self.opt_out)
        held = present.contents
        edits = self._unimport(present)
        edits[self.scope.marker] = None
        if self.scope is Scope.LOCAL and held[Scope.PROJECT.marker] is not None:
            edits[DISABLED] = b""
        if self.opt_out:
            edits[OPT_OUT] = held[OPT_OUT] or b""
        return edits

    def _unimport(self, present: Present) -> Edits:
        """Return the host file without the import line, when it has it."""
        host = present.contents[self.scope.host]
        if host is None:
            return {}
        left = ImportLine(self.scope.line).removed(host)
        if left == host:
            return {}
        removed = left == b"" and not present.host_linked
        return {self.scope.host: None if removed else left}


def _require_project(scope: Scope, flag: str, *, asked: bool) -> None:
    """Raise when the opt-out option ``flag`` was asked outside project scope."""
    if asked and scope is not Scope.PROJECT:
        msg = f"{flag} changes a committed file; add --scope project"
        raise RefusedError(msg)
