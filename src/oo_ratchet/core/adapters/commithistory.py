"""Read from git which commits changed each scanned file."""

from __future__ import annotations

import logging
import os
import shutil
from collections import defaultdict
from collections.abc import Iterator, Sequence
from pathlib import Path

from oo_ratchet.core.domain.cochange import CoChanges

from .gitrepo import GitRepo, git_output

logger = logging.getLogger(__name__)

MAX_FILES = 30
"""A commit that touches more of the scanned files says nothing about which
belong together. Only those count: a squashed pull request carries tests,
documents and records with it."""

MIN_COMMITS = 20
"""A shorter history is no evidence."""

_TIMEOUT = 60
_LOG = (
    "log",
    "--no-merges",
    "--topo-order",
    "--root",
    "--no-show-signature",
    "--name-status",
    "-M",
    "-z",
    "--format=%x01%H",
    "HEAD",
    "--",
)

type _Change = tuple[str, str, str]
"""A status letter, the name before the commit and the name after it."""


def read_history(start: Path, files: Sequence[Path]) -> CoChanges:
    """Return the commits that touched each of ``files``, renames followed.

    The history is that of the repository holding ``start``. Merge commits and
    commits of more than ``MAX_FILES`` of ``files`` are left out. Without git,
    outside a repository, before the first commit, in a shallow clone and with
    fewer than ``MIN_COMMITS`` commits there is no evidence; the diagnostic log
    says which.

    Raises:
        GitError: a git command fails in a repository.
        IncompleteScanError: git refuses the repository.
    """
    if shutil.which("git") is None:
        return _unread("git is not installed")
    git = GitRepo.stateless(start)
    root = git.root
    if root is None:
        return _unread(f"{start} is not in a git repository")
    if reason := _no_evidence(git):
        return _unread(reason)
    log = list(_commits(git_output(root, list(_LOG), _TIMEOUT)))
    if len(log) < MIN_COMMITS:
        return _unread(f"the history has fewer than {MIN_COMMITS} commits")
    wanted = _within(files, root.resolve())
    found = _touches(log, frozenset(wanted))
    return CoChanges({wanted[name]: frozenset(c) for name, c in found.items()})


def _no_evidence(git: GitRepo) -> str:
    """Return why the history of ``git`` says nothing, "" when it can be read."""
    if git.resolve("HEAD") is None:
        return "the repository has no commit"
    if git.run(["rev-parse", "--is-shallow-repository"]) != "false\n":
        return "the clone is shallow"
    return ""


def _unread(reason: str) -> CoChanges:
    logger.info("history not read: %s", reason)
    return CoChanges()


def _within(files: Sequence[Path], root: Path) -> dict[str, Path]:
    """Return each of ``files`` under ``root``, by its name in the repository."""
    placed = ((path.resolve(), path) for path in files)
    return {
        real.relative_to(root).as_posix(): path
        for real, path in placed
        if real.is_relative_to(root)
    }


def _commits(log: bytes) -> Iterator[tuple[str, list[_Change]]]:
    """Yield each commit of the ``-z`` ``log`` with the files it changed."""
    for record in ("\0" + os.fsdecode(log)).split("\0\x01")[1:]:
        commit, *tokens = record.split("\0")
        yield commit, list(_changes(iter(tokens)))


def _changes(tokens: Iterator[str]) -> Iterator[_Change]:
    """Yield each change the ``--name-status`` ``tokens`` of one commit name."""
    for token in tokens:
        if status := token.strip()[:1]:
            old = next(tokens)
            yield status, old, next(tokens) if status in "RC" else old


def _touches(
    log: list[tuple[str, list[_Change]]], wanted: frozenset[str]
) -> dict[str, set[str]]:
    """Return the commits of ``log``, newest first, that touched each wanted file."""
    today: dict[str, str | None] = {}
    found: defaultdict[str, set[str]] = defaultdict(set)
    for commit, changes in log:
        touched = wanted.intersection(filter(None, _step_back(today, changes)))
        if len(touched) <= MAX_FILES:
            for name in touched:
                found[name].add(commit)
    return found


def _step_back(
    today: dict[str, str | None], changes: list[_Change]
) -> list[str | None]:
    """Return today's names of the files one commit changed, and go back past it.

    A rename hands the file its older name and an added name stops standing
    for it: what had that name before is another file.
    """
    names = [today.get(new, new) for _, _, new in changes]
    today.update(dict.fromkeys(new for status, _, new in changes if status in "ACR"))
    today.update(
        (old, name)
        for (status, old, _), name in zip(changes, names, strict=True)
        if status == "R"
    )
    return names
