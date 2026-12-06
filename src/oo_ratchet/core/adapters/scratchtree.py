"""Detached checkouts of single commits, and the commits that lead to HEAD."""

from __future__ import annotations

import logging
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import mkdtemp
from typing import TYPE_CHECKING, ClassVar, Self

from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.core.domain.rounds import Commit

from .gitrepo import GitRepo

if TYPE_CHECKING:
    from collections.abc import Generator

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
        """Bind to the repository that contains ``start``."""
        self = super().__new__(cls)
        self._git = GitRepo.stateless(start)
        return self

    @contextmanager
    def open(self, ref: str) -> Generator[_Checkout]:
        """Yield the detached checkout of ``ref``; GitError if it cannot be made."""
        root = self._git.root
        if root is None:
            raise GitError("not inside a git repository")
        top = Path(mkdtemp(prefix="oo-scratch-"))
        tree = top / root.name  # the checkout keeps the repository's directory name
        try:
            args = ["worktree", "add", "--quiet", "--detach", str(tree), ref]
            if self._git.run(args, _CHECKOUT_TIMEOUT) is None:
                raise GitError(f"cannot check out {ref} in a scratch directory")
            yield _Checkout(tree)
        finally:
            self._remove(top, tree)

    def _remove(self, top: Path, tree: Path) -> None:
        """Unregister and delete only this checkout; other worktrees are left be."""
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

    _LOG: ClassVar[list[str]] = [
        "log",
        "-z",
        "--no-show-signature",
        "--format=%H%x00%s",
    ]
    _HASH: ClassVar[re.Pattern[str]] = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

    _git: GitRepo

    def __new__(cls, start: Path) -> Self:
        """Bind to the repository that contains ``start``."""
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
        log = self._git.run([*self._LOG, "-1", sha])
        commits = self._parse(log, sha)
        if len(commits) != 1:
            raise GitError(f"cannot read the commit {sha}")
        return commits[0]

    def _after(self, start: str) -> tuple[Commit, ...]:
        args = [*self._LOG, "--first-parent", "--reverse", f"{start}..HEAD"]
        return self._parse(self._git.run(args), start)

    @staticmethod
    def _parse(log: str | None, ref: str) -> tuple[Commit, ...]:
        """Parse NUL-delimited ``hash, subject`` fields; refuse anything else."""
        if log is None:
            raise GitError(f"cannot list the commits from {ref} to HEAD")
        fields = log.split("\0")
        fields.pop()  # -z ends every record with a NUL, so the last field is empty
        return GitCommitPath._commits(fields, ref)

    @staticmethod
    def _commits(fields: list[str], ref: str) -> tuple[Commit, ...]:
        pairs = list(zip(fields[::2], fields[1::2], strict=False))
        well_formed = len(fields) % 2 == 0 and all(
            GitCommitPath._HASH.fullmatch(sha) for sha, _ in pairs
        )
        if not well_formed:
            raise GitError(f"unexpected git log output after {ref}")
        return tuple(Commit(sha, subject) for sha, subject in pairs)
