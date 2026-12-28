"""Read from git which commits changed each scanned file."""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Sequence
from pathlib import Path

from oo_ratchet.core.domain.cochange import CoChanges
from oo_ratchet.core.domain.cochangepolicy import co_changes
from oo_ratchet.core.domain.errors import GitError

from .commitlog import read_log
from .gitrepo import GitRepo, git_output

logger = logging.getLogger(__name__)

MIN_COMMITS = 20
"""A shorter history, merges not counted, is no evidence."""


def read_history(start: Path, files: Sequence[Path]) -> CoChanges:
    """Return the commits that touched each of ``files``, renames followed.

    The history is that of the repository holding ``start``; with ``GIT_DIR``
    set, as in a git hook, it is the one git works in from the working
    directory. Merge commits, commits of too many of ``files``,
    state files and any file the branches name in two ways are left out, and a
    module and its own tests are one file. Without git, outside a repository,
    before the first commit, in a shallow clone, with fewer than
    ``MIN_COMMITS`` commits and with no file in the repository there is no
    evidence; the diagnostic log says which.

    Raises:
        GitError: a git command fails in a repository, or HEAD cannot be read.
        IncompleteScanError: git refuses the repository.
    """
    if shutil.which("git") is None:
        return _unread("git is not installed")
    git = GitRepo.stateless(Path.cwd() if "GIT_DIR" in os.environ else start)
    root = git.root
    if root is None:
        return _unread(f"{start} is not in a git repository")
    if reason := _no_evidence(git, root):
        return _unread(reason)
    wanted = _within(files, root.resolve())
    if not wanted:
        return _unread(f"no scanned file is inside the repository at {root}")
    log = read_log(root)
    if sum(not commit.is_merge for commit in log) < MIN_COMMITS:
        counted = f"{MIN_COMMITS} commits, merges not counted"
        return _unread(f"the history has fewer than {counted}")
    history = co_changes(log, wanted)
    # With GIT_DIR set away from the work tree, the names do not match.
    silent = "no commit names a scanned file"
    return history if history.commits else _unread(silent)


def _no_evidence(git: GitRepo, root: Path) -> str:
    """Return why the history of ``git`` says nothing, "" when it can be read."""
    if git.resolve("HEAD") is None:
        # git names the branch HEAD is on even before its first commit, and
        # cannot when the branch is there and unreadable.
        if git.run(["symbolic-ref", "-q", "HEAD"]) is None:
            raise GitError(f"git cannot read HEAD in {root}")
        return "the repository has no commit"
    probe = git_output(root, ["rev-parse", "--is-shallow-repository"])
    return "" if probe.strip() == b"false" else "the clone is shallow"


def _unread(reason: str) -> CoChanges:
    logger.info("history not read: %s", reason)
    return CoChanges()


def _within(files: Sequence[Path], root: Path) -> dict[str, Path]:
    """Return each of ``files`` under ``root``, by its name in the repository.

    A file under ``.punt-labs/`` holds state and is not counted.
    """
    placed = ((path.resolve(), path) for path in files)
    named = (
        (real.relative_to(root), path)
        for real, path in placed
        if real.is_relative_to(root)
    )
    return {n.as_posix(): path for n, path in named if ".punt-labs" not in n.parts}
