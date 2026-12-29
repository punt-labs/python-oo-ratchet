"""What a sparse checkout keeps off the disk at or below one path."""

from __future__ import annotations

import os
from functools import cached_property, lru_cache
from pathlib import Path, PurePosixPath
from typing import Self

from oo_ratchet.core.domain.errors import IncompleteScanError

from .checkoutroot import ends_search
from .presence import Presence
from .snapshot import WorkTree, real_path

# Bytes 4 to 8 of an index, after its signature, in each format git writes.
_INDEX_VERSIONS = frozenset(version.to_bytes(4) for version in (2, 3, 4))


class SparseCheckout:
    """The source a git checkout holds at a path only in its index.

    Such a file is committed source like any other: a scan that leaves it out
    measures less than the repository holds. A file that is on disk is not
    among them, whatever its index entry says.
    """

    _path: Path

    def __new__(cls, path: Path) -> Self:
        """Look at ``path``, which need not be on disk."""
        self = super().__new__(cls)
        self._path = path
        return self

    def holds_file(self) -> bool:
        """Return whether the path is a file, on disk or left in the index."""
        return Presence(self._path).is_file() or self.contents() is not None

    def files(self) -> list[Path]:
        """Return the Python files left off the disk, spelled under the path.

        The path itself is one when it is such a file, whatever its name, as a
        file on disk is when it is named.
        """
        return [self._path / name for name in self._names if self._is_source(name)]

    def holds_directory(self) -> bool:
        """Return whether the path is a directory left off the disk.

        Any file below makes it one, Python or not, as it would on disk.
        """
        return any(name.parts for name in self._names)

    def directories(self, pattern: Path) -> set[Path]:
        """Return the directories left off the disk that ``pattern`` matches.

        ``pattern`` is spelled under the path, as a source root is.
        """
        if not pattern.is_relative_to(self._path):
            return set()
        wanted = str(pattern.relative_to(self._path))
        held = {d for name in self._names for d in name.parents}
        return {
            self._path / directory
            for directory in held
            if directory.full_match(wanted)
            and not Presence(self._path / directory).exists()
        }

    def contents(self) -> bytes | None:
        """Return the indexed contents of the file, ``None`` if it is not one.

        A symlink gives the contents of the file it leads to.
        """
        if Presence(self._path).exists() or self._tree is None:
            return None
        name = self._inside.as_posix()
        if not self._tree.holds(name):
            return None
        found = real_path(self._tree, name)
        return None if found is None else self._tree.read(found)

    @staticmethod
    def _is_source(name: PurePosixPath) -> bool:
        """Return whether an entry, relative to the path, is a file to measure."""
        is_the_path = not name.parts
        is_module = name.suffix == ".py" and not name.name.startswith(".")
        return is_the_path or is_module

    @cached_property
    def _spot(self) -> Path:
        return self._path.resolve()

    @cached_property
    def _tree(self) -> WorkTree | None:
        """Return the checkout holding the path, if it can leave files out."""
        for directory in (self._spot, *self._spot.parents):
            if Presence(directory / ".git").exists():
                version = _skipping_index(directory)
                return None if version is None else _listed((directory, version))
        return None

    @property
    def _inside(self) -> PurePosixPath:
        """Return the path relative to the top of its checkout."""
        tree = self._tree
        top = self._spot if tree is None else tree.root
        return PurePosixPath(self._spot.relative_to(top).as_posix())

    @cached_property
    def _names(self) -> list[PurePosixPath]:
        """Return the skipped entries at or below the path, relative to it."""
        if self._tree is None:
            return []
        inside = self._inside
        return [
            entry.relative_to(inside)
            for entry in map(PurePosixPath, self._tree.skipped())
            if entry.is_relative_to(inside)
        ]


type _Version = tuple[str | None, int, int, int]
"""Which index a listing was read from: its name and its file's state."""


@lru_cache(maxsize=4)
def _listed(index: tuple[Path, _Version]) -> WorkTree:
    """Return the one reader of a checkout while its index is one version.

    A reader lists the index once, so a run that asks about many files asks git
    once. A rewritten index is another version, read afresh.
    """
    checkout, _ = index
    return WorkTree(checkout)


def _skipping_index(checkout: Path) -> _Version | None:
    """Return the version of an index of ``checkout`` that can skip a file.

    ``None`` when it cannot: git records skip-worktree from index version 3 on,
    so a version 2 index that shares no other answers without starting git. A
    ``.git`` entry that cannot be classified raises ``BoundaryError``, and an
    index that does not start as one raises ``IncompleteScanError``.
    """
    ends_search(checkout)
    marker = checkout / ".git"
    try:
        if marker.is_file():
            named = marker.read_text(encoding="utf-8").partition(":")[2]
            marker = checkout / named.strip()
        with (marker / "index").open("rb") as index:
            header = index.read(8)
            state = os.fstat(index.fileno())
        shared = any(marker.glob("sharedindex.*"))
    except FileNotFoundError:
        return None  # no index, so no entry in it
    except OSError as exc:
        msg = f"cannot read the index of {checkout}: {exc.strerror or exc}"
        raise IncompleteScanError(msg) from exc
    if not (_format_of(header, checkout) > 2 or shared):
        return None
    named_index = os.environ.get("GIT_INDEX_FILE")
    return named_index, state.st_mtime_ns, state.st_size, state.st_ino


def _format_of(header: bytes, checkout: Path) -> int:
    """Return the index format ``header`` declares, one git writes."""
    if header[:4] != b"DIRC" or header[4:] not in _INDEX_VERSIONS:
        msg = f"cannot read the index of {checkout}: not a git index header"
        raise IncompleteScanError(msg)
    return int.from_bytes(header[4:])
