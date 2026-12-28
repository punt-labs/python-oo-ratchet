"""Read from git which commits changed each scanned file."""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.cochange import CoChanges

from .gitrepo import GitRepo

MAX_FILES = 30
"""A commit that touches more files says nothing about which belong together."""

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


class CommitHistory:
    """The history of one repository, read once for all the files asked about."""

    _git: GitRepo

    def __new__(cls, git: GitRepo) -> Self:
        """Read the history through ``git``."""
        self = super().__new__(cls)
        self._git = git
        return self

    def read(self, files: Sequence[Path]) -> CoChanges:
        """Return the commits that touched each of ``files``, renames followed.

        Merge commits and commits of more than ``MAX_FILES`` files are left
        out. Outside a repository, before the first commit, in a shallow clone
        and with fewer than ``MIN_COMMITS`` commits there is no evidence.

        Raises:
            GitError: git fails.
        """
        root = self._git.root
        if root is None or self._git.resolve("HEAD") is None or self._is_shallow():
            return CoChanges()
        log = list(_commits(self._git.output(list(_LOG), _TIMEOUT)))
        if len(log) < MIN_COMMITS:
            return CoChanges()
        wanted = _within(files, root.resolve())
        found = _touches(log, frozenset(wanted))
        return CoChanges({wanted[name]: frozenset(c) for name, c in found.items()})

    def _is_shallow(self) -> bool:
        answer = self._git.output(["rev-parse", "--is-shallow-repository"])
        return answer.strip() == b"true"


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
    tokens = iter(os.fsdecode(log).split("\0"))
    commit, changes = "", list[_Change]()
    for token in tokens:
        if token.startswith("\x01"):
            if commit:
                yield commit, changes
            commit, changes = token[1:], []
            continue
        status = token.strip()[:1]
        if status:
            old = next(tokens)
            new = next(tokens) if status in "RC" else old
            changes.append((status, old, new))
    if commit:
        yield commit, changes


def _touches(
    log: list[tuple[str, list[_Change]]], wanted: frozenset[str]
) -> dict[str, set[str]]:
    """Return the commits of ``log``, newest first, that touched each wanted file.

    Going back in time, a rename hands the file its older name and an added
    name stops standing for it: what had that name before is another file.
    """
    today: dict[str, str | None] = {}
    found: defaultdict[str, set[str]] = defaultdict(set)
    for commit, changes in log:
        names = [today.get(new, new) for _, _, new in changes]
        if len(changes) <= MAX_FILES:
            for name in wanted.intersection(filter(None, names)):
                found[name].add(commit)
        born = [new for status, _, new in changes if status in "ACR"]
        today.update(dict.fromkeys(born))
        today.update(
            (old, name)
            for (status, old, _), name in zip(changes, names, strict=True)
            if status == "R"
        )
    return found
