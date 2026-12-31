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
from typing import TYPE_CHECKING, Protocol, Self

from oo_ratchet.core.application.enablement_plan import (
    DisablePlan,
    Edits,
    EnablePlan,
    Present,
    RefusedError,
)
from oo_ratchet.core.domain.enablestate import EnableState
from oo_ratchet.core.domain.errors import IncompleteScanError, StateError
from oo_ratchet.core.domain.importline import ImportLineError
from oo_ratchet.core.domain.scope import DISABLED, OPT_OUT, Scope

from .checkout import Change, Checkout
from .gitrepo import GitRepo

if TYPE_CHECKING:
    from collections.abc import Callable

    type Plan = EnablePlan | DisablePlan

logger = logging.getLogger(__name__)

_STILL_LOADS = (
    "The project's guide still loads from CLAUDE.md; "
    "--scope project turns oo-ratchet off for everyone."
)

_REFRESH_PROJECT = (
    "The project's guide is committed; to rewrite it run "
    "oo-ratchet enable --scope project --refresh"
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
    refresh: bool = False
    """Whether ``enable`` was asked to rewrite the guide."""
    note: str = ""
    """What else a person should be told."""
    held_back: str = ""
    """A changed file to keep out of the commit."""

    def as_json(self) -> dict[str, object]:
        """Return the one JSON object of the run."""
        committed = self._to_commit() if self.scope is Scope.PROJECT else ()
        return {
            "ok": True,
            "enabled": self.on,
            "scope": self.scope.value,
            "changed": [asdict(change) for change in self.changes],
            "commit": [change.path for change in committed],
            "not_ignored": list(self.not_ignored),
            "note": self.note,
        }

    def warning(self) -> str:
        """Return the line for stderr about files git would commit, else nothing."""
        if not self.not_ignored:
            return ""
        return (
            f"oo-ratchet: warning: git would commit {', '.join(self.not_ignored)}; "
            "add these lines to .gitignore: .punt-labs/local/, CLAUDE.local.md "
            "and .claude/settings.local.json "
            "(and git rm --cached a file already tracked)\n"
        )

    def lines(self) -> list[str]:
        """Return the report a person reads."""
        covered = self.shared and self.scope is Scope.LOCAL
        lines = self._summary(covered=covered)
        if covered and not self.on:
            lines.append(_STILL_LOADS)
        if covered and self.refresh:
            lines.append(_REFRESH_PROJECT)
        if self.note:
            lines.append(self.note)
        return lines

    def _to_commit(self) -> tuple[Change, ...]:
        return tuple(c for c in self.changes if c.path != self.held_back)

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
        listed = self._to_commit()
        changed = [f"  {change.change} {change.path}" for change in listed]
        return [f"oo-ratchet {state} {where}. {then}", *changed]


class EnablementError(Exception):
    """A step failed; the message says why and which steps were done."""

    @classmethod
    def after(cls, why: str, done: tuple[Change, ...]) -> Self:
        """Return the error saying ``why`` and what had been ``done``."""
        made = ", ".join(f"{c.change} {c.path}" for c in done)
        state = f"already done: {made}" if made else "nothing was changed"
        return cls(f"{why} ({state})")


class Told(Protocol):
    """What a step after the writes reports."""

    @property
    def message(self) -> str:
        """Return the line a person reads."""
        ...


class Enablement:
    """The files that record oo-ratchet as on in the repository at one root."""

    _root: Path

    def __new__(cls, root: Path) -> Self:
        """Act on the repository whose work tree is ``root``."""
        self = super().__new__(cls)
        self._root = root
        return self

    @property
    def root(self) -> Path:
        """Return the repository's work tree."""
        return self._root

    @classmethod
    def holding(cls, start: Path) -> Self:
        """Act on the git repository whose work tree holds ``start``.

        Raises:
            EnablementError: ``start`` is in no git repository.
        """
        root = GitRepo(start).root
        if root is None:
            msg = f"not inside a git repository: {start}"
            raise EnablementError(msg)
        return cls(root)

    @classmethod
    def state_of(cls, start: Path) -> EnableState:
        """Return the state in the checkout holding ``start``; off outside one.

        Raises:
            EnablementError: a file that decides it cannot be read.
        """
        try:
            root = GitRepo(start).root
            if root is None:
                return EnableState()
            files = Checkout(root)
            return EnableState(
                project=files.read(Scope.PROJECT.marker) is not None,
                local=files.read(Scope.LOCAL.marker) is not None,
                opted_out=not files.holds(OPT_OUT, None),
                local_off=not files.holds(DISABLED, None),
            )
        except (OSError, StateError, IncompleteScanError) as exc:
            msg = f"cannot read whether oo-ratchet is enabled: {exc}"
            raise EnablementError(msg) from exc

    def switch[T: Told](self, plan: Plan, then: Callable[[], T]) -> tuple[Switched, T]:
        """Make the files differ as ``plan`` asks, run ``then``, and say what changed.

        ``then`` may write the scope's settings file, which counts as a change of
        this run. A run with nothing to change locks nothing.

        Raises:
            EnablementError: the plan refuses, a file cannot take the change, or
                git fails; the message names what was already done.
        """
        files = Checkout(self._root)
        scope = plan.scope
        told = "The Claude Code plugin step was skipped."
        try:
            note = plan.note(self._present(files, plan))
            self._write(files, plan)
            with files.watched(scope.settings):
                after = then()
            told = after.message
            not_ignored = self._not_ignored(files, plan)
            shared = files.read(Scope.PROJECT.marker) is not None
        except (
            RefusedError,
            OSError,
            ImportLineError,
            StateError,
            IncompleteScanError,
        ) as exc:
            logger.info("Enablement failed", exc_info=True)
            host = isinstance(exc, ImportLineError)
            why = f"{scope.host} {exc}" if host else str(exc)
            if files.done:
                why = f"{why}. {told}"
            raise EnablementError.after(why, files.done) from exc
        done = Switched(
            on=isinstance(plan, EnablePlan),
            scope=scope,
            changes=files.done,
            shared=shared,
            not_ignored=not_ignored,
            refresh=isinstance(plan, EnablePlan) and plan.refresh,
            note=note,
        )
        return done, after

    @classmethod
    def _write(cls, files: Checkout, plan: Plan) -> None:
        """Change what ``plan`` asks, from what the files hold under the locks.

        Both files other tools edit are locked, whatever the first read asked.
        A link that leads out of the repository is refused, the settings file's
        included: Claude Code writes it too, for the plugin. ``disable`` leaves
        a broken settings link alone.
        """
        scope = plan.scope
        files.require_inside({scope.settings: b""})
        if isinstance(plan, EnablePlan):
            files.require_openable({scope.settings: b""})
        wanted = cls._changes(files, plan)
        if not wanted:
            return
        hosts = (scope.host, scope.settings)
        locks = {files.lock_of(host): b"" for host in hosts}
        files.require_openable({**locks, **wanted})
        with files.locked(*hosts):
            for _ in range(
                2
            ):  # the second drops from the record what the first retired
                changes = cls._changes(files, plan)
                files.require_openable(changes)
                cls._apply(files, scope, changes)

    @staticmethod
    def _present(files: Checkout, plan: Plan) -> Present:
        """Return what the files ``plan`` reads hold now."""
        return Present(
            contents={path: files.read(path) for path in plan.reads},
            opted_out=not files.holds(OPT_OUT, None),
            host_linked=files.linked(plan.scope.host),
        )

    @classmethod
    def _not_ignored(cls, files: Checkout, plan: Plan) -> tuple[str, ...]:
        """Return the local files of this run that git would commit.

        ``enable`` answers for every file it wants there, so a run that changes
        nothing warns again; ``disable`` only for the files it changed.
        """
        if plan.scope is Scope.PROJECT:
            return ()
        if isinstance(plan, EnablePlan):
            wanted = plan.edits(cls._present(files, plan))
            written = (change.path for change in files.done)
            paths = list(dict.fromkeys((*wanted, *written)))
        else:
            paths = [change.path for change in files.done]
        return tuple(files.committable(paths))

    @classmethod
    def _changes(cls, files: Checkout, plan: Plan) -> Edits:
        """Return the planned edits that would change a file, in order."""
        return {
            path: data
            for path, data in plan.edits(cls._present(files, plan)).items()
            if not files.holds(path, data)
        }

    @staticmethod
    def _apply(files: Checkout, scope: Scope, edits: Edits) -> None:
        """Check the host file first, then change the files in order."""
        for path in (scope.host, scope.settings):
            if path in edits:
                files.require_writable(path)
        for path, data in edits.items():
            files.put(path, data)
