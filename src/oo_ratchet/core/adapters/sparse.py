"""What a sparse checkout keeps off the disk at or below one path."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Self

from oo_ratchet.core.domain.errors import IncompleteScanError

from .checkoutroot import ends_search
from .presence import Presence
from .snapshot import WorkTree, real_path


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

    def files(self) -> list[Path]:
        """Return the Python files left off the disk, spelled under the path."""
        return [
            self._path / name
            for name in self._names
            if name.suffix == ".py" and not name.name.startswith(".")
        ]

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
        if self._tree is None or Presence(self._path).exists():
            return None
        name = self._inside.as_posix()
        if not self._tree.holds(name):
            return None
        found = real_path(self._tree, name)
        return None if found is None else self._tree.read(found)

    @cached_property
    def _spot(self) -> Path:
        return self._path.resolve()

    @cached_property
    def _tree(self) -> WorkTree | None:
        """Return the checkout holding the path, if it can leave files out."""
        for directory in (self._spot, *self._spot.parents):
            if Presence(directory / ".git").exists():
                return WorkTree(directory) if _may_skip(directory) else None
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


def _may_skip(checkout: Path) -> bool:
    """Return whether the index of ``checkout`` can hold a skip-worktree entry.

    Git records the flag from index version 3 on, so a version 2 index that
    shares no other index answers without starting git. A ``.git`` entry that
    cannot be classified raises ``BoundaryError``.
    """
    ends_search(checkout)
    marker = checkout / ".git"
    try:
        if marker.is_file():
            named = marker.read_text(encoding="utf-8").partition(":")[2]
            marker = checkout / named.strip()
        with (marker / "index").open("rb") as index:
            header = index.read(8)
        shared = any(marker.glob("sharedindex.*"))
    except FileNotFoundError:
        return False  # no index, so no entry in it
    except OSError as exc:
        msg = f"cannot read the index of {checkout}: {exc.strerror or exc}"
        raise IncompleteScanError(msg) from exc
    return shared or int.from_bytes(header[4:8]) > 2
