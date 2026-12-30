"""The git side of a design comparison: the base commit, its tree and the renames."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.scratchtree import GitScratchTree
from oo_ratchet.core.domain.errors import GitError

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


class ShadowTree:
    """Resolve a base commit and check it out as an isolated detached tree."""

    _git: GitRepo

    def __new__(cls, start: Path) -> Self:
        """Bind to the repository that contains ``start``.

        A sparse checkout can leave ``start`` off the disk, so git is asked
        from the nearest folder above it that is there.
        """
        self = super().__new__(cls)
        there = next(p for p in (start, *start.parents) if p.is_dir())
        self._git = GitRepo(there)
        return self

    def root_over(self, paths: list[Path], message: str) -> Path:
        """Return the repository root, or raise ``GitError(message)``."""
        root = self._git.root
        if root is None or not all(p.is_relative_to(root) for p in paths):
            raise GitError(message)
        return root

    def fork_point(self, ref: str) -> str:
        """Return the commit where ``ref`` diverges from HEAD."""
        commit = self._git.resolve(ref)
        out = self._git.run(["merge-base", commit, "HEAD"]) if commit else None
        if not out or not out.strip():
            raise GitError("--base-ref has no resolvable merge base with HEAD")
        return out.strip()

    def renames(self, base: str) -> dict[str, str]:
        """Return the paths renamed since ``base``, as new path to old path."""
        return self._git.changes_since(base).renames

    @contextmanager
    def checkout(self, base: str) -> Generator[Path]:
        """Yield the detached base tree without touching the caller's checkout."""
        root = self._git.root
        if root is None:
            raise GitError("--base-ref requires a git repository")
        with GitScratchTree(root).open(base, "for --base-ref") as found:
            yield found.root
