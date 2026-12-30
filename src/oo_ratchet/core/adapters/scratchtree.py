"""Detached checkouts of single commits, and the commits that lead to HEAD."""

from __future__ import annotations

import logging
import re
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.core.domain.rounds import Commit

from .gitrepo import GitRepo
from .scratchfolder import ScratchFolder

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
    logged as a warning naming the directory and never fails the run. A run that
    was killed could not remove its checkout, so the next one does.
    """

    _git: GitRepo

    def __new__(cls, start: Path) -> Self:
        """Bind to the repository that contains ``start``."""
        self = super().__new__(cls)
        self._git = GitRepo(start)
        return self

    @contextmanager
    def open(self, ref: str, purpose: str = "") -> Generator[_Checkout]:
        """Yield the detached checkout of ``ref``; GitError if it cannot be made.

        The error carries git's own words, and ``purpose`` says why the
        checkout was wanted.
        """
        root = self._git.root
        if root is None:
            raise GitError("not inside a git repository")
        self._remove_abandoned()
        folder = ScratchFolder.create()
        tree = (
            folder.path / root.name
        )  # the checkout keeps the repository's directory name
        try:
            args = ["add", "--quiet", "--detach", str(tree), ref]
            done = self._git.worktree(args, _CHECKOUT_TIMEOUT)
            if done.returncode != 0:
                why = f" {purpose}" if purpose else ""
                raise GitError(
                    f"cannot check out {ref} in a scratch directory{why}: "
                    f"{done.stderr.strip() or f'git exit {done.returncode}'}"
                )
            yield _Checkout(tree)
        finally:
            self._remove(folder, tree)

    def _remove_abandoned(self) -> None:
        """Remove each checkout a killed run left registered in this repository."""
        for tree in self._registered():
            folder = ScratchFolder.abandoned(tree.parent)
            if folder is not None:
                logger.info("Removing the checkout a killed run left: %s", tree)
                self._remove(folder, tree)

    def _remove(self, folder: ScratchFolder, tree: Path) -> None:
        """Unregister and delete only this checkout; other worktrees are left be.

        Forced twice: a checkout that was cut short is still locked by git.
        """
        args = ["remove", "--force", "--force", str(tree)]
        if self._git.worktree(args).returncode and tree in self._registered():
            logger.warning(
                "could not unregister the scratch worktree %s: a stale worktree "
                "registration remains; `git worktree prune` clears it",
                tree,
            )
        folder.remove()

    def _registered(self) -> tuple[Path, ...]:
        """Return the top of each work tree git has registered here."""
        listing = self._git.worktree(["list", "--porcelain", "-z"]).stdout
        return tuple(
            Path(field.removeprefix("worktree "))
            for field in listing.split("\0")
            if field.startswith("worktree ")
        )


_LOG = ["log", "-z", "--no-show-signature", "--format=%H%x00%s"]
_HASH = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def commits_since(start: Path, ref: str) -> tuple[Commit, ...]:
    """Return ``ref`` and every commit after it on the first-parent path.

    The repository is the one that contains ``start``. The commits are oldest
    first.

    Raises GitError naming ``ref`` when it is not a commit, or is not an
    ancestor of HEAD.
    """
    git = GitRepo(start)
    sha = git.resolve(ref)
    if sha is None:
        raise GitError(f"{ref} does not name a commit")
    if git.run(["merge-base", "--is-ancestor", sha, "HEAD"]) is None:
        raise GitError(f"{ref} is not an ancestor of HEAD")
    chain = git.run(["rev-list", "--first-parent", "HEAD"])
    if chain is None or sha not in chain.split():
        raise GitError(f"{ref} is not on the first-parent path to HEAD")
    return (_one(git, sha), *_after(git, sha))


def _one(git: GitRepo, sha: str) -> Commit:
    commits = _parse(git.run([*_LOG, "-1", sha]), sha)
    if len(commits) != 1:
        raise GitError(f"cannot read the commit {sha}")
    return commits[0]


def _after(git: GitRepo, start: str) -> tuple[Commit, ...]:
    args = [*_LOG, "--first-parent", "--reverse", f"{start}..HEAD"]
    return _parse(git.run(args), start)


def _parse(log: str | None, ref: str) -> tuple[Commit, ...]:
    """Parse NUL-delimited ``hash, subject`` fields; refuse anything else."""
    if log is None:
        raise GitError(f"cannot list the commits from {ref} to HEAD")
    fields = log.split("\0")
    fields.pop()  # -z ends every record with a NUL, so the last field is empty
    pairs = list(zip(fields[::2], fields[1::2], strict=False))
    well_formed = len(fields) % 2 == 0 and all(_HASH.fullmatch(sha) for sha, _ in pairs)
    if not well_formed:
        raise GitError(f"unexpected git log output after {ref}")
    return tuple(Commit(sha, subject) for sha, subject in pairs)
