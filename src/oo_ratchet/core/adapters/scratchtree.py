"""Detached checkouts of single commits, and the commits that lead to HEAD."""

from __future__ import annotations

import logging
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import mkdtemp
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.core.domain.rounds import Commit

from .gitrepo import GitRepo

if TYPE_CHECKING:
    from collections.abc import Iterator

logger = logging.getLogger(__name__)

_CHECKOUT_TIMEOUT = 300


class _Checkout:
    """One checked-out commit: only its root is public."""

    _root: Path

    def __new__(cls, root: Path) -> Self:
        self = super().__new__(cls)
        self._root = root
        return self

    @property
    def root(self) -> Path:
        """Return the top of the checkout."""
        return self._root


class GitScratchTree:
    """Check a commit out detached in a temporary directory, then remove it.

    The caller's work tree and index are not touched. A removal that fails is
    logged as a warning naming the directory and never fails the run.
    """

    _git: GitRepo

    def __new__(cls, start: Path) -> Self:
        self = super().__new__(cls)
        self._git = GitRepo.stateless(start)
        return self

    @contextmanager
    def open(self, ref: str) -> Iterator[_Checkout]:
        """Yield the detached checkout of ``ref``; GitError if it cannot be made."""
        top = Path(mkdtemp(prefix="oo-scratch-"))
        tree = top / "tree"
        try:
            args = ["worktree", "add", "--quiet", "--detach", str(tree), ref]
            if self._git.run(args, _CHECKOUT_TIMEOUT) is None:
                raise GitError(f"cannot check out {ref} in a scratch directory")
            yield _Checkout(tree)
        finally:
            self._remove(top)

    def _remove(self, top: Path) -> None:
        """Unregister and delete only this checkout; other worktrees are left be."""
        tree = top / "tree"
        if (
            tree.exists()
            and self._git.run(["worktree", "remove", "--force", str(tree)]) is None
        ):
            logger.warning(
                "could not unregister the scratch worktree %s: a stale worktree "
                "registration remains; `git worktree prune` clears it",
                tree,
            )
        try:
            shutil.rmtree(top)
        except OSError as exc:
            logger.warning("could not remove the scratch directory %s: %s", top, exc)


class GitCommitPath:
    """The starting commit and every commit after it on the first-parent path."""

    _git: GitRepo

    def __new__(cls, start: Path) -> Self:
        self = super().__new__(cls)
        self._git = GitRepo.stateless(start)
        return self

    def since(self, ref: str) -> tuple[Commit, ...]:
        """Return the start and each later commit, oldest first.

        Raises GitError naming ``ref`` when it is not a commit, or is not an
        ancestor of HEAD.
        """
        start = self._git.resolve(ref)
        if start is None:
            raise GitError(f"{ref} does not name a commit")
        ancestor = ["merge-base", "--is-ancestor", start, "HEAD"]
        if self._git.run(ancestor) is None:
            raise GitError(f"{ref} is not an ancestor of HEAD")
        chain = self._git.run(["rev-list", "--first-parent", "HEAD"])
        if chain is None or start not in chain.split():
            raise GitError(f"{ref} is not on the first-parent path to HEAD")
        return (self._one(start), *self._after(start))

    def _one(self, sha: str) -> Commit:
        log = self._git.run(["log", "-1", "--format=%H%x00%s", sha])
        return self._parse(log, sha)[0]

    def _after(self, start: str) -> tuple[Commit, ...]:
        args = ["log", "--first-parent", "--reverse", "--format=%H%x00%s"]
        log = self._git.run([*args, f"{start}..HEAD"])
        return self._parse(log, start)

    @staticmethod
    def _parse(log: str | None, ref: str) -> tuple[Commit, ...]:
        if log is None:
            raise GitError(f"cannot list the commits from {ref} to HEAD")
        pairs = (line.partition("\x00") for line in log.splitlines() if line)
        return tuple(Commit(sha, subject) for sha, _, subject in pairs)
