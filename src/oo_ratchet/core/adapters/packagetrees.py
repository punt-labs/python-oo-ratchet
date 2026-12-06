"""Classify paths of a commit or the working tree as packages."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Self

from . import nullisting
from .presence import Presence


class PackageTree:
    """Classify committed and live paths with the same package ancestry rules."""

    _files: frozenset[Path]

    def __new__(cls, paths: Iterable[str]) -> Self:
        """Index the file ``paths`` of one tree for ``package_at`` and ``path_at``."""
        self = super().__new__(cls)
        self._files = frozenset(Path(p) for p in paths)
        return self

    @classmethod
    def base(cls, ref: str, root: Path) -> Self:
        """Read the committed files, preserving unusual path bytes."""
        return cls(
            nullisting.nul_listing(root, ["ls-tree", "-r", "--name-only", "-z", ref])
        )

    @classmethod
    def working(cls, root: Path) -> Self:
        """Read tracked and untracked files that still exist."""
        args = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]
        return cls(
            p
            for p in nullisting.nul_listing(root, args)
            if Presence(root / p).is_file()
        )

    def package_at(self, name: str) -> bool:
        """Recognize regular or namespace roots, never nested namesakes."""
        return any(
            p.name == name and not self._nested(p)
            for file in self._files
            if file.suffix == ".py"
            for p in file.parents
        )

    def _nested(self, path: Path) -> bool:
        return any(p / "__init__.py" in self._files for p in path.parents)

    def path_at(self, path: str) -> bool:
        """Return whether a file or directory exists in this snapshot."""
        prefix = Path(path)
        return prefix == Path() or any(
            file == prefix or prefix in file.parents for file in self._files
        )
