"""Turn oo-ratchet on and off in one repository: guide, marker and import line.

``CLAUDE.md`` and ``CLAUDE.local.md`` are the owner's: only the import line
changes, under the lock every tool that edits that file takes. Every file is
read and checked before anything is written, and a write that would not change
a file is not made.
"""

from __future__ import annotations

import errno
import logging
import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.importline import ImportLine, ImportLineError
from oo_ratchet.core.domain.scope import Scope

from .atomicfile import AtomicFile
from .gitprocess import run_text
from .gitrepo import GitRepo

if sys.platform != "win32":
    import fcntl

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable

    type Wanted = Callable[[_Files], Edits]

logger = logging.getLogger(__name__)

_GIT_TIMEOUT = 10
_DISABLED = f"{Scope.LOCAL.home}/disabled"

_STILL_LOADS = (
    "The project's guide still loads from CLAUDE.md; "
    "--scope project turns oo-ratchet off for everyone."
)

type Edits = dict[str, bytes | None]
"""Each path to hold these bytes, or to be removed (``None``)."""


@dataclass(frozen=True, slots=True)
class Change:
    """One file changed: its path from the root and created, updated or removed."""

    path: str
    change: str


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


def _not_ignored_by_git(root: Path, name: str) -> bool:
    """Return whether git would take up the untracked file ``name``.

    A question git cannot answer counts as yes.
    """
    command = ["git", "check-ignore", "-q", "--", name]
    try:
        status = run_text(command, cwd=root, timeout=_GIT_TIMEOUT).returncode
    except (OSError, subprocess.TimeoutExpired):
        logger.info("git check-ignore did not run for %s", name, exc_info=True)
        return True
    if status == 1:  # git's answer: not ignored
        return True
    if status != 0:  # git failed
        logger.info("git check-ignore exited %d for %s", status, name)
        return True
    return False


class _Files:
    """Change files under one root, remembering each change made."""

    _root: Path
    _done: list[Change]

    def __new__(cls, root: Path) -> Self:
        """Change files under ``root``."""
        self = super().__new__(cls)
        self._root = root
        self._done = []
        return self

    @property
    def done(self) -> tuple[Change, ...]:
        """Return the changes made so far, in order."""
        return tuple(self._done)

    def read(self, path: str) -> bytes | None:
        """Return the bytes at ``path``, ``None`` when there is no file."""
        try:
            return (self._root / path).read_bytes()
        except FileNotFoundError:
            return None

    def holds(self, path: str, data: bytes | None) -> bool:
        """Return whether ``path`` already is as ``data`` asks.

        ``None`` asks for no entry at all: a link to nothing is still an entry.
        """
        if data is None:
            entry = self._root / path
            return not (entry.exists() or entry.is_symlink())
        return self.read(path) == data

    def emptied(self, path: str, left: bytes) -> bytes | None:
        """Return what ``path`` holds once it is left with ``left``.

        A host file left empty is removed (``None``), unless it is a symbolic
        link, which is kept and its target emptied.
        """
        is_left_empty = left == b""
        is_link = (self._root / path).is_symlink()
        is_removed = is_left_empty and not is_link
        return None if is_removed else left

    def put(self, path: str, data: bytes | None) -> None:
        """Make ``path`` hold ``data``, or remove it when ``data`` is ``None``.

        A link is kept and its target written.
        """
        before = self.read(path)
        if data is None:
            (self._root / path).unlink()
            self._done.append(Change(path, "removed"))
            return
        AtomicFile((self._root / path).resolve(), path).write(data)
        self._done.append(Change(path, "created" if before is None else "updated"))

    def committable(self, paths: Iterable[str]) -> list[str]:
        """Return the changes among ``paths`` that git would commit.

        That is a tracked file, removed or not, and a file git does not ignore.

        A link is judged by the file a write would reach; one outside the work
        tree is no file of this repository. A question git cannot answer counts
        against the path.
        """
        root = self._root.resolve()
        repo = GitRepo.stateless(root)
        found: list[str] = []
        for path in paths:
            target = (root / path).resolve()
            if not target.is_relative_to(root):
                continue
            name = target.relative_to(root).as_posix()
            tracked = repo.run(["ls-files", "--", f":(literal){name}"])
            if tracked != "" or (target.exists() and _not_ignored_by_git(root, name)):
                found.append(name)
        return found

    def require_writable(self, path: str) -> None:
        """Refuse an existing file marked read-only before anything is changed.

        A rename would replace it whatever its mode says.

        Raises:
            PermissionError: the file at ``path`` is not writable.
        """
        target = self._root / path
        if target.exists() and not os.access(target, os.W_OK):
            raise PermissionError(errno.EACCES, "not writable", str(target))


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

    def enable(self, guide: bytes, scope: Scope) -> Switched:
        """Deposit ``guide``, write the scope's marker and import the guide.

        At local scope in a project-enabled repository the project's files
        already cover the checkout: only a local ``disabled`` marker is removed.

        Raises:
            EnablementError: a file cannot take the change.
        """

        def wanted(files: _Files) -> Edits:
            edits: Edits = {}
            if scope is Scope.PROJECT or files.read(Scope.PROJECT.marker) is None:
                edits[scope.guide] = guide
                edits[scope.marker] = files.read(scope.marker) or b""
                line = ImportLine(scope.line)
                edits[scope.host] = line.added(files.read(scope.host) or b"")
            if scope is Scope.LOCAL:
                edits[_DISABLED] = None
            return edits

        return self._switched(scope, wanted, on=True)

    def disable(self, scope: Scope) -> Switched:
        """Remove the scope's import line and marker; guides and state stay.

        At local scope in a project-enabled repository a ``disabled`` marker
        records that this checkout is off.

        Raises:
            EnablementError: a file cannot take the change.
        """

        def wanted(files: _Files) -> Edits:
            edits: Edits = {}
            host = files.read(scope.host)
            if host is not None:
                left = ImportLine(scope.line).removed(host)
                if left != host:
                    edits[scope.host] = files.emptied(scope.host, left)
            edits[scope.marker] = None
            if scope is Scope.LOCAL and files.read(Scope.PROJECT.marker) is not None:
                edits[_DISABLED] = b""
            return edits

        return self._switched(scope, wanted, on=False)

    def _switched(self, scope: Scope, wanted: Wanted, *, on: bool) -> Switched:
        """Make the files ``wanted`` differ; a run with none to change locks nothing."""
        files = _Files(self._root)
        try:
            if self._changes(files, wanted):
                with self._locked(scope):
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
        files: _Files, scope: Scope, wanted: Wanted, *, on: bool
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
    def _changes(files: _Files, wanted: Wanted) -> Edits:
        """Return the wanted edits that would change a file, in order."""
        return {
            path: data
            for path, data in wanted(files).items()
            if not files.holds(path, data)
        }

    @staticmethod
    def _apply(files: _Files, scope: Scope, edits: Edits) -> None:
        """Check the host file first, then change the files in order."""
        if scope.host in edits:
            files.require_writable(scope.host)
        for path, data in edits.items():
            files.put(path, data)

    @contextmanager
    def _locked(self, scope: Scope) -> Generator[None]:
        """Hold the sibling lock shared by every tool that edits the host file.

        win32 has no ``fcntl``; there it holds nothing.
        """
        if sys.platform == "win32":
            yield
            return
        with (self._root / f".{scope.host}.punt-import.lock").open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield
