"""Turn oo-ratchet on and off in one repository: guide, marker and import line.

``CLAUDE.md`` is the repository owner's: only the import line changes, under the
lock every tool that edits that file takes. It is read and checked before
anything is written, and a write that would not change a file is not made.
"""

from __future__ import annotations

import errno
import logging
import os
import sys
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.importline import ImportLine, UnclosedFenceError

from .atomicfile import AtomicFile
from .gitrepo import GitRepo

if sys.platform != "win32":
    import fcntl

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

logger = logging.getLogger(__name__)

_HOME = ".punt-labs/oo-ratchet"
_GUIDE = f"{_HOME}/CLAUDE.md"
_MARKER = f"{_HOME}/enabled"
_HOST = "CLAUDE.md"
_LOCK = f".{_HOST}.punt-import.lock"
_IMPORT = ImportLine(f"@{_GUIDE}")


@dataclass(frozen=True, slots=True)
class Change:
    """One file changed: its path from the root and created, updated or removed."""

    path: str
    change: str


@dataclass(frozen=True, slots=True)
class Switched:
    """What ``enable`` (``on``) or ``disable`` changed, and so what to commit."""

    on: bool
    changes: tuple[Change, ...]

    def as_json(self) -> dict[str, object]:
        """Return the one JSON object of the run."""
        return {
            "ok": True,
            "enabled": self.on,
            "changed": [asdict(change) for change in self.changes],
            "commit": [change.path for change in self.changes],
        }

    def lines(self) -> list[str]:
        """Return the report a person reads."""
        state = "enabled" if self.on else "disabled"
        if not self.changes:
            return [f"oo-ratchet is already {state}; nothing changed."]
        changed = [f"  {change.change} {change.path}" for change in self.changes]
        return [f"oo-ratchet {state}. Commit these changes:", *changed]


class EnablementError(Exception):
    """A step failed; the message says why and which steps were done."""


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

    def write(self, path: str, data: bytes) -> None:
        """Make ``path`` hold ``data``; a link is kept and its target written."""
        before = self.read(path)
        if before == data:
            return
        AtomicFile((self._root / path).resolve(), path).write(data)
        self._done.append(Change(path, "created" if before is None else "updated"))

    def remove(self, path: str) -> None:
        """Remove ``path`` when it is there."""
        try:
            (self._root / path).unlink()
        except FileNotFoundError:
            return
        self._done.append(Change(path, "removed"))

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

    def enable(self, guide: bytes) -> Switched:
        """Deposit ``guide``, write the marker and import the guide.

        Raises:
            EnablementError: ``CLAUDE.md`` cannot take the line, or a write failed.
        """

        def steps(files: _Files) -> None:
            line = self._edited(files, _IMPORT.added)
            files.write(_GUIDE, guide)
            if files.read(_MARKER) is None:
                files.write(_MARKER, b"")
            if line is not None:
                files.write(_HOST, line)

        return Switched(on=True, changes=self._run(steps))

    def disable(self) -> Switched:
        """Remove the import line and the marker; the guide and state files stay.

        Raises:
            EnablementError: ``CLAUDE.md`` cannot be rewritten, or a removal failed.
        """

        def steps(files: _Files) -> None:
            line = self._edited(files, _IMPORT.removed)
            if line is not None:
                files.write(_HOST, line)
            files.remove(_MARKER)

        # Where neither exists there is nothing to undo and no lock file to leave.
        if not any((self._root / path).exists() for path in (_HOST, _MARKER)):
            return Switched(on=False, changes=())
        return Switched(on=False, changes=self._run(steps))

    @staticmethod
    def _edited(files: _Files, edit: Callable[[bytes], bytes]) -> bytes | None:
        """Return ``CLAUDE.md`` as ``edit`` leaves it, ``None`` when unchanged."""
        before = files.read(_HOST)
        after = edit(before or b"")
        if after == (before or b""):
            return None
        files.require_writable(_HOST)
        return after

    def _run(self, steps: Callable[[_Files], None]) -> tuple[Change, ...]:
        """Run ``steps`` under the lock; a failure names what was already done."""
        files = _Files(self._root)
        try:
            with self._locked():
                steps(files)
        except (OSError, UnclosedFenceError) as exc:
            logger.info("Enablement failed", exc_info=True)
            why = f"{_HOST} {exc}" if isinstance(exc, UnclosedFenceError) else exc
            done = ", ".join(f"{c.change} {c.path}" for c in files.done)
            state = f"already done: {done}" if done else "nothing was changed"
            msg = f"{why} ({state})"
            raise EnablementError(msg) from exc
        return files.done

    @contextmanager
    def _locked(self) -> Generator[None]:
        """Hold the sibling lock shared by every tool that edits ``CLAUDE.md``.

        win32 has no ``fcntl``; there it holds nothing.
        """
        if sys.platform == "win32":
            yield
            return
        with (self._root / _LOCK).open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield
