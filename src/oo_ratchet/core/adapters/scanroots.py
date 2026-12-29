"""The directories and files one scan was given, inside one repository."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from typing import Self

from .sparse import SparseCheckout


class ScanRoots:
    """Say whether a recorded path lies in the source a scan was given.

    A root is a directory or one file. No roots means the whole repository.
    Paths are compared with every link followed, so a deleted file still has
    its place.
    """

    _repo: Path
    _roots: tuple[Path, ...]

    def __new__(cls, repo: Path, roots: Iterable[Path] = ()) -> Self:
        """Hold the repository root ``repo`` and the scanned ``roots``."""
        self = super().__new__(cls)
        self._repo = Path(os.path.realpath(repo))
        self._roots = tuple(Path(os.path.realpath(root)) for root in roots)
        return self

    def covers(self, relative: str) -> bool:
        """Return whether the repo-relative ``relative`` lies in a scanned root."""
        path = Path(os.path.realpath(self._repo / relative))
        return not self._roots or any(self._holds(root, path) for root in self._roots)

    def nested(self) -> tuple[str, ...]:
        """Return the roots that are part of a package of this repository.

        Such a root has a directory above it, inside the repository, that
        holds an ``__init__.py``: the directories between the two may be
        namespace folders with none. A repository checked out inside another's
        package is whole.
        """
        return tuple(str(root) for root in self._roots if self._in_package(root))

    def _in_package(self, root: Path) -> bool:
        return any(
            SparseCheckout(above / "__init__.py").holds_file()
            for above in root.parents
            if self._holds(self._repo, above)
        )

    @staticmethod
    def _holds(root: Path, path: Path) -> bool:
        return path == root or root in path.parents
