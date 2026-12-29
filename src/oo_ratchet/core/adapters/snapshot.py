"""The files git lists, in the work tree or at a commit, and their contents."""

from __future__ import annotations

import os
from collections import deque
from collections.abc import Iterable, Iterator
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Protocol, Self

from oo_ratchet.core.domain.errors import IncompleteScanError

from .gitrepo import git_output
from .presence import Presence

_SYMLINK = b"120000"
_SUBMODULE = b"160000"
_MOST_LINKS = 40
_ROOT_PYPROJECT = "pyproject.toml"


class Snapshot(Protocol):
    """One state of a repository. Paths are relative to ``root``, with ``/``."""

    @property
    def root(self) -> Path:
        """Return the repository root."""
        ...

    @property
    def editable(self) -> bool:
        """Return whether this state can still be corrected: the work tree."""
        ...

    def names(self) -> Iterable[str]:
        """Return every listed path."""
        ...

    def link(self, path: str) -> str | None:
        """Return the target of the listed symlink ``path``, else ``None``."""
        ...

    def is_file(self, path: str) -> bool:
        """Return whether ``path`` is a listed regular file."""
        ...

    def holds(self, path: str) -> bool:
        """Return whether something is at ``path``, listed or not."""
        ...

    def read(self, path: str) -> bytes:
        """Return the contents of the listed file ``path``."""
        ...

    def label(self, path: str) -> str:
        """Return how to name ``path`` in a message."""
        ...


class WorkTree:
    """The files of a directory as they are now.

    At a repository root git lists them: tracked, or untracked and not ignored.
    The root ``pyproject.toml`` is listed whenever it is on disk, ignored or not.
    A file a sparse checkout leaves off the disk is read from the index.
    Elsewhere the directory is walked, without virtual environments.
    """

    _root: Path

    def __new__(cls, root: Path) -> Self:
        """Read the directory ``root``."""
        self = super().__new__(cls)
        self._root = root.absolute()
        return self

    @property
    def root(self) -> Path:
        """Return the directory read."""
        return self._root

    @property
    def editable(self) -> bool:
        """Return ``True``: the work tree can be corrected."""
        return True

    def names(self) -> Iterable[str]:
        """Return every listed path."""
        return self._names

    def skipped(self) -> Iterable[str]:
        """Return the listed paths a sparse checkout leaves off the disk."""
        return self._skipped_entries.keys()

    def link(self, path: str) -> str | None:
        """Return the target of the listed symlink ``path``, else ``None``."""
        if path in self._skipped_entries:
            mode, _ = self._skipped_entries[path]
            return os.fsdecode(self.read(path)) if mode == _SYMLINK else None
        here = self._root / path
        if path not in self._names or not here.is_symlink():
            return None
        # The root pyproject is read through its link, wherever that leads.
        if path == _ROOT_PYPROJECT and not self._lists(here.resolve()):
            return None
        return str(here.readlink())

    def is_file(self, path: str) -> bool:
        """Return whether ``path`` is a listed regular file."""
        if path in self._skipped_entries:
            return self._skipped_entries[path][0] != _SYMLINK
        return path in self._names and Presence(self._root / path).is_file()

    def holds(self, path: str) -> bool:
        """Return whether something is at ``path``, listed or not."""
        return path in self._skipped_entries or Presence(self._root / path).exists()

    def read(self, path: str) -> bytes:
        """Return the contents of the file ``path``."""
        if path in self._skipped_entries:
            return _blob(self._root, self._skipped_entries[path][1])
        return (self._root / path).read_bytes()

    def label(self, path: str) -> str:
        """Return the full path of ``path``."""
        return str(self._root / path)

    @property
    def _governed(self) -> bool:
        """Return whether the directory is a repository root."""
        return Presence(self._root / ".git").exists()

    @cached_property
    def _skipped_entries(self) -> dict[str, tuple[bytes, str]]:
        """Map each skip-worktree entry absent from disk to its mode and object.

        One that is on disk is read there like any file, edits included.
        """
        if not self._governed:
            return {}
        listing = git_output(self._root, ["ls-files", "-z", "-t", "--stage"])
        found: dict[str, tuple[bytes, str]] = {}
        for entry in filter(None, listing.split(b"\0")):
            facts, _, path = entry.partition(b"\t")
            tag, mode, sha, _ = facts.split()
            name = os.fsdecode(path)
            if tag == b"S" and mode != _SUBMODULE and self._absent(name):
                found[name] = (mode, sha.decode())
        return found

    def _lists(self, file: Path) -> bool:
        """Return whether the resolved ``file`` is a listed path."""
        root = self._root.resolve()
        return file.is_relative_to(root) and (
            file.relative_to(root).as_posix() in self._names
        )

    def _absent(self, path: str) -> bool:
        """Return whether nothing is at ``path``, not even a broken link."""
        here = self._root / path
        return not (here.is_symlink() or Presence(here).exists())

    @cached_property
    def _names(self) -> frozenset[str]:
        if not self._governed:
            return frozenset(self._walked(self._root))
        args = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]
        listing = git_output(self._root, args)
        listed = frozenset(map(os.fsdecode, filter(None, listing.split(b"\0"))))
        if Presence(self._root / _ROOT_PYPROJECT).is_file():
            return listed | {_ROOT_PYPROJECT}
        return listed

    @classmethod
    def _walked(cls, root: Path) -> Iterator[str]:
        for directory, dirs, files in root.walk(on_error=cls._unlisted):
            links = [d for d in dirs if (directory / d).is_symlink()]
            # Pruned in place, so the walk never enters them.
            dirs[:] = [d for d in dirs if not cls._skipped(directory / d)]
            for name in (*files, *links):
                yield (directory / name).relative_to(root).as_posix()

    @staticmethod
    def _skipped(directory: Path) -> bool:
        """Return whether a walk leaves out git's own files and environments."""
        return directory.name == ".git" or Presence(directory / "pyvenv.cfg").exists()

    @staticmethod
    def _unlisted(exc: OSError) -> None:
        msg = f"cannot read {exc.filename}: {exc.strerror or exc}"
        raise IncompleteScanError(msg) from exc


class CommitTree:
    """The files of one commit, read from git's objects without an export."""

    _root: Path
    _ref: str

    def __new__(cls, root: Path, ref: str) -> Self:
        """Read the commit ``ref`` of the repository at ``root``."""
        self = super().__new__(cls)
        self._root = root
        self._ref = ref
        return self

    @property
    def root(self) -> Path:
        """Return the repository root."""
        return self._root

    @property
    def editable(self) -> bool:
        """Return ``False``: a commit is what it is."""
        return False

    def names(self) -> Iterable[str]:
        """Return every path of the commit."""
        return self._blobs.keys()

    def link(self, path: str) -> str | None:
        """Return the target of the symlink ``path``, else ``None``."""
        mode, _ = self._blobs.get(path, (b"", ""))
        return os.fsdecode(self.read(path)) if mode == _SYMLINK else None

    def is_file(self, path: str) -> bool:
        """Return whether ``path`` is a regular file of the commit."""
        return path in self._blobs and self._blobs[path][0] != _SYMLINK

    def holds(self, path: str) -> bool:
        """Return whether the commit has ``path``."""
        return path in self._blobs

    def read(self, path: str) -> bytes:
        """Return the contents of ``path`` at the commit."""
        return _blob(self._root, self._blobs[path][1])

    def label(self, path: str) -> str:
        """Return ``path`` with the commit it is read at."""
        return f"{path} at {self._ref}"

    @cached_property
    def _blobs(self) -> dict[str, tuple[bytes, str]]:
        """Map each file and symlink of the commit to its mode and object."""
        listing = git_output(self._root, ["ls-tree", "-r", "-z", self._ref])
        found: dict[str, tuple[bytes, str]] = {}
        for entry in filter(None, listing.split(b"\0")):
            facts, _, path = entry.partition(b"\t")
            mode, kind, sha = facts.split()
            if kind == b"blob":
                found[os.fsdecode(path)] = (mode, sha.decode())
        return found


def _blob(root: Path, sha: str) -> bytes:
    """Return the contents of the git object ``sha``."""
    return git_output(root, ["cat-file", "blob", sha])


def real_path(snapshot: Snapshot, path: str) -> str | None:
    """Return the listed file ``path`` leads to through listed symlinks.

    ``None`` when it leads to no listed file, or out of the repository.
    """
    pending = deque(PurePosixPath(path).parts)
    done: list[str] = []
    links = 0
    while pending:
        done.append(pending.popleft())
        target = snapshot.link("/".join(done))
        if target is None:
            continue
        done.pop()
        links += 1
        joined = Path(os.path.normpath(snapshot.root.joinpath(*done, target)))
        if links > _MOST_LINKS or not joined.is_relative_to(snapshot.root):
            return None
        pending.extendleft(reversed(joined.relative_to(snapshot.root).parts))
        done = []
    found = "/".join(done)
    return found if snapshot.is_file(found) else None
