"""Change the files of one checkout, remembering each change made."""

from __future__ import annotations

import errno
import logging
import os
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from .atomicfile import AtomicFile
from .gitprocess import run_text
from .gitrepo import GitRepo

if sys.platform != "win32":
    import fcntl

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Iterator

    from oo_ratchet.core.application.enablement_plan import Edits

logger = logging.getLogger(__name__)

_GIT_TIMEOUT = 10
_LOCKS = ".*.punt-import.lock"


class LinkOutsideError(OSError):
    """A write would follow a symbolic link out of the repository."""


@dataclass(frozen=True, slots=True)
class Change:
    """One file changed: its path from the root and created, updated or removed."""

    path: str
    change: str


class Checkout:
    """The files under one repository root, named by their paths from it."""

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
        """Return the changes made so far, in order, each once."""
        return tuple(dict.fromkeys(self._done))

    @contextmanager
    def watched(self, path: str) -> Generator[None]:
        """Count what another program does to ``path`` meanwhile as a change."""
        before = self.read(path)
        yield
        after = self.read(path)
        if after == before:
            return
        ours = next((c for c in self._done if c.path == path), None)
        if ours is None:
            verb = "removed" if after is None else "updated"
            self._done.append(Change(path, "created" if before is None else verb))
            return
        at = self._done.index(ours)
        if after is None:
            self._done[at : at + 1] = (
                [] if ours.change == "created" else [Change(path, "removed")]
            )
        elif ours.change == "removed":
            self._done[at] = Change(path, "updated")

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

    def linked(self, path: str) -> bool:
        """Return whether ``path`` is a symbolic link."""
        return (self._root / path).is_symlink()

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
        repo = GitRepo(root)
        found: list[str] = []
        for path in paths:
            target = (root / path).resolve()
            if not target.is_relative_to(root):
                continue
            name = target.relative_to(root).as_posix()
            tracked = repo.run(["ls-files", "--", f":(literal){name}"])
            if tracked != "" or (target.exists() and self._not_ignored(name)):
                found.append(name)
        return found

    def require_inside(self, edits: Edits) -> None:
        """Refuse ``edits`` that would follow a link out of the repository.

        A removal takes the entry itself, so only the directories above it count.

        Raises:
            LinkOutsideError: a link on the way to a path leads outside.
        """
        root = self._root.resolve()
        for entry in self._links(edits):
            target = (self._root / entry).resolve()
            if target.is_relative_to(root):
                continue
            shown = str(target) if str(target).isprintable() else repr(str(target))
            msg = (
                f"{entry.as_posix()} is a symbolic link that leads outside the "
                f"repository, to {shown}"
            )
            raise LinkOutsideError(msg)

    def require_openable(self, edits: Edits) -> None:
        """Refuse ``edits`` through a link that leads outside or is broken.

        Raises:
            LinkOutsideError: a link on the way to a path leads outside.
            OSError: a link on the way is broken, so it cannot be written.
        """
        self.require_inside(edits)
        for entry in self._links(edits):
            self._require_unbroken(self._root / entry, entry)

    def require_writable(self, path: str) -> None:
        """Refuse an existing file marked read-only before anything is changed.

        A rename would replace it whatever its mode says.

        Raises:
            PermissionError: the file at ``path`` is not writable.
        """
        target = self._root / path
        if target.exists() and not os.access(target, os.W_OK):
            raise PermissionError(errno.EACCES, "not writable", str(target))

    @staticmethod
    def lock_of(host: str) -> str:
        """Return the lock file every tool editing ``host`` takes, beside it."""
        path = Path(host)
        return (path.parent / f".{path.name}.punt-import.lock").as_posix()

    @contextmanager
    def locked(self, *hosts: str) -> Generator[None]:
        """Hold the lock of each of ``hosts``, in the order given.

        A lock file stays: a tool waiting on one that another removed would hold
        a lock nobody else takes. git is told to ignore it instead.
        """
        with ExitStack() as held:
            for host in hosts:
                held.enter_context(self._lock(self.lock_of(host)))
            yield

    @contextmanager
    def _lock(self, path: str) -> Generator[None]:
        """Hold the lock file ``path``; win32 has no ``fcntl`` and holds nothing."""
        if sys.platform == "win32":
            yield
            return
        (self._root / path).parent.mkdir(parents=True, exist_ok=True)
        with (self._root / path).open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if self._not_ignored(path):
                self._exclude_locks()
            yield

    def _exclude_locks(self) -> None:
        """Add the lock pattern to git's untracked ignore file, ``info/exclude``.

        It is the one ignore file no commit carries, so a local run changes no
        tracked file.

        Raises:
            OSError: git names no such file, or it cannot be written.
        """
        command = ["git", "rev-parse", "--git-path", "info/exclude"]
        try:
            ran = run_text(command, cwd=self._root, timeout=_GIT_TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            msg = f"git did not name info/exclude in {_GIT_TIMEOUT} s"
            raise OSError(msg) from exc
        if ran.returncode != 0:
            msg = f"git cannot name info/exclude: {ran.stderr.strip()}"
            raise OSError(msg)
        exclude = self._root / ran.stdout.removesuffix("\n")
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a+b") as handle:
            handle.seek(0)
            held = handle.read()
            if _LOCKS.encode() in held.splitlines():
                return
            unended = bool(held) and not held.endswith(b"\n")
            handle.write((b"\n" if unended else b"") + f"{_LOCKS}\n".encode())

    def _links(self, edits: Edits) -> Iterator[Path]:
        """Yield each link, named from the root, that ``edits`` would follow."""
        for path, data in edits.items():
            parts = Path(path).parts
            followed = parts if data is not None else parts[:-1]
            for end in range(1, len(followed) + 1):
                entry = Path(*followed[:end])
                if (self._root / entry).is_symlink():
                    yield entry

    @staticmethod
    def _require_unbroken(link: Path, entry: Path) -> None:
        """Raise when a directory before a ``..`` of ``link``'s chain is missing.

        The system cannot open such a link, so what is written where it
        resolves to would never be read through it.
        """
        step, seen = link, set[Path]()
        while step.is_symlink() and step not in seen:
            seen.add(step)
            target = step.readlink()
            parts = target.parts
            ups = (i for i, part in enumerate(parts) if part == "..")
            if not all(step.parent.joinpath(*parts[:i]).is_dir() for i in ups):
                msg = (
                    f"{entry.as_posix()} is a broken link to {link.readlink()}: a "
                    "directory on the way is missing, so it cannot be written"
                )
                raise OSError(msg)
            step = step.parent / target

    def _not_ignored(self, name: str) -> bool:
        """Return whether git would take up the untracked file ``name``.

        A question git cannot answer counts as yes.
        """
        command = ["git", "check-ignore", "-q", "--", name]
        try:
            ran = run_text(command, cwd=self._root.resolve(), timeout=_GIT_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            logger.info("git check-ignore did not run for %s", name, exc_info=True)
            return True
        if ran.returncode == 1:  # git's answer: not ignored
            return True
        if ran.returncode != 0:  # git failed
            logger.info("git check-ignore exited %d for %s", ran.returncode, name)
            return True
        return False
