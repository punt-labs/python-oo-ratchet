"""Turn oo-ratchet on and off in one repository: guide, marker and import line.

``CLAUDE.md`` and ``CLAUDE.local.md`` are the owner's: only the import line
changes, under the lock every tool that edits that file takes. Every file is
read and checked before anything is written, and a write that would not change
a file is not made.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.importline import ImportLine, ImportLineError
from oo_ratchet.core.domain.scope import DISABLED, OPT_OUT, Scope

from .checkout import Change, Checkout, Edits
from .gitrepo import GitRepo

if TYPE_CHECKING:
    from collections.abc import Callable

    type Wanted = Callable[[Checkout], Edits]

logger = logging.getLogger(__name__)

_STILL_LOADS = (
    "The project's guide still loads from CLAUDE.md; "
    "--scope project turns oo-ratchet off for everyone."
)


@dataclass(frozen=True, slots=True)
class Switched:
    """What ``enable`` (``on``) or ``disable`` changed in one scope."""

    on: bool
    scope: Scope
    changes: tuple[Change, ...]
    shared: bool
    """Whether the project is enabled, which a local run does not change."""
    not_ignored: tuple[str, ...]
    """The local scope's files that git would commit."""

    def as_json(self) -> dict[str, object]:
        """Return the one JSON object of the run."""
        committed = self.changes if self.scope is Scope.PROJECT else ()
        return {
            "ok": True,
            "enabled": self.on,
            "scope": self.scope.value,
            "changed": [asdict(change) for change in self.changes],
            "commit": [change.path for change in committed],
            "not_ignored": list(self.not_ignored),
        }

    def warning(self) -> str:
        """Return the line for stderr about files git would commit, else nothing."""
        if not self.not_ignored:
            return ""
        return (
            f"oo-ratchet: warning: git would commit {', '.join(self.not_ignored)}; "
            "add these lines to .gitignore: .punt-labs/local/ and CLAUDE.local.md "
            "(and git rm --cached a file already tracked)\n"
        )

    def lines(self) -> list[str]:
        """Return the report a person reads."""
        covered = self.shared and self.scope is Scope.LOCAL
        lines = self._summary(covered=covered)
        if covered and not self.on:
            lines.append(_STILL_LOADS)
        return lines

    def _summary(self, *, covered: bool) -> list[str]:
        state = "enabled" if self.on else "disabled"
        where = f"({self.scope.value} scope)"
        if not self.changes:
            by = "for the project" if covered and self.on else where
            return [f"oo-ratchet is already {state} {by}; nothing changed."]
        then = (
            "Commit these changes:"
            if self.scope is Scope.PROJECT
            else "Changed, nothing to commit:"
        )
        changed = [f"  {change.change} {change.path}" for change in self.changes]
        return [f"oo-ratchet {state} {where}. {then}", *changed]


class EnablementError(Exception):
    """A step failed; the message says why and which steps were done."""

    @classmethod
    def after(cls, why: str, done: tuple[Change, ...]) -> Self:
        """Return the error saying ``why`` and what had been ``done``."""
        made = ", ".join(f"{c.change} {c.path}" for c in done)
        state = f"already done: {made}" if made else "nothing was changed"
        return cls(f"{why} ({state})")


class Enablement:
    """The files that record oo-ratchet as on in the repository at one root."""

    _root: Path

    def __new__(cls, root: Path) -> Self:
        """Act on the repository whose work tree is ``root``."""
        self = super().__new__(cls)
        self._root = root
        return self

    @classmethod
    def holding(cls, start: Path) -> Self:
        """Act on the git repository whose work tree holds ``start``.

        Raises:
            EnablementError: ``start`` is in no git repository.
        """
        root = GitRepo.stateless(start).root
        if root is None:
            msg = f"not inside a git repository: {start}"
            raise EnablementError(msg)
        return cls(root)

    def enable(
        self, guide: bytes, scope: Scope, *, clear_opt_out: bool = False
    ) -> Switched:
        """Deposit ``guide``, write the scope's marker and import the guide.

        At local scope in a project-enabled repository the project's files
        already cover the checkout: only a local ``disabled`` marker is removed.
        ``clear_opt_out`` lifts the project's opt-out, at project scope only.

        Raises:
            EnablementError: the project opted out, or a file cannot take the change.
        """
        self._require_project(scope, "--clear-opt-out", asked=clear_opt_out)

        def wanted(files: Checkout) -> Edits:
            edits: Edits = {}
            if clear_opt_out:
                edits[OPT_OUT] = None
            elif not files.holds(OPT_OUT, None):
                msg = (
                    f"{OPT_OUT} exists: this project keeps oo-ratchet off. To lift "
                    "it, run oo-ratchet enable --scope project --clear-opt-out"
                )
                raise EnablementError.after(msg, ())
            if scope is Scope.PROJECT or files.read(Scope.PROJECT.marker) is None:
                edits[scope.guide] = guide
                edits[scope.marker] = files.read(scope.marker) or b""
                line = ImportLine(scope.line)
                edits[scope.host] = line.added(files.read(scope.host) or b"")
            if scope is Scope.LOCAL:
                edits[DISABLED] = None
            return edits

        return self._switched(scope, wanted, on=True)

    def disable(self, scope: Scope, *, opt_out: bool = False) -> Switched:
        """Remove the scope's import line and marker; guides and state stay.

        At local scope in a project-enabled repository a ``disabled`` marker
        records that this checkout is off. ``opt_out`` also records, at project
        scope only, that the project keeps oo-ratchet off.

        Raises:
            EnablementError: a file cannot take the change.
        """
        self._require_project(scope, "--opt-out", asked=opt_out)

        def wanted(files: Checkout) -> Edits:
            edits: Edits = {}
            host = files.read(scope.host)
            if host is not None:
                left = ImportLine(scope.line).removed(host)
                if left != host:
                    edits[scope.host] = files.emptied(scope.host, left)
            edits[scope.marker] = None
            if scope is Scope.LOCAL and files.read(Scope.PROJECT.marker) is not None:
                edits[DISABLED] = b""
            if opt_out:
                edits[OPT_OUT] = files.read(OPT_OUT) or b""
            return edits

        return self._switched(scope, wanted, on=False)

    @staticmethod
    def _require_project(scope: Scope, flag: str, *, asked: bool) -> None:
        """Raise when the opt-out option ``flag`` was asked outside project scope."""
        if asked and scope is not Scope.PROJECT:
            msg = f"{flag} changes a committed file; add --scope project"
            raise EnablementError(msg)

    def _switched(self, scope: Scope, wanted: Wanted, *, on: bool) -> Switched:
        """Make the files ``wanted`` differ; a run with none to change locks nothing."""
        files = Checkout(self._root)
        lock = f".{scope.host}.punt-import.lock"
        try:
            if changes := self._changes(files, wanted):
                if on:  # the approved refusal is enable's alone
                    files.require_inside({lock: b"", **changes})
                with files.locked(lock):
                    self._apply(files, scope, self._changes(files, wanted))
            not_ignored = self._not_ignored(files, scope, wanted, on=on)
            shared = files.read(Scope.PROJECT.marker) is not None
        except (OSError, ImportLineError) as exc:
            logger.info("Enablement failed", exc_info=True)
            host = isinstance(exc, ImportLineError)
            why = f"{scope.host} {exc}" if host else str(exc)
            raise EnablementError.after(why, files.done) from exc
        return Switched(
            on=on,
            scope=scope,
            changes=files.done,
            shared=shared,
            not_ignored=not_ignored,
        )

    @staticmethod
    def _not_ignored(
        files: Checkout, scope: Scope, wanted: Wanted, *, on: bool
    ) -> tuple[str, ...]:
        """Return the local files of this run that git would commit.

        ``enable`` answers for every file it wants there, so a run that changes
        nothing warns again; ``disable`` only for the files it changed.
        """
        if scope is Scope.PROJECT:
            return ()
        paths = list(wanted(files)) if on else [c.path for c in files.done]
        return tuple(files.committable(paths))

    @staticmethod
    def _changes(files: Checkout, wanted: Wanted) -> Edits:
        """Return the wanted edits that would change a file, in order."""
        return {
            path: data
            for path, data in wanted(files).items()
            if not files.holds(path, data)
        }

    @staticmethod
    def _apply(files: Checkout, scope: Scope, edits: Edits) -> None:
        """Check the host file first, then change the files in order."""
        if scope.host in edits:
            files.require_writable(scope.host)
        for path, data in edits.items():
            files.put(path, data)
