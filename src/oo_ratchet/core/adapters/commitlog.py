"""Read a repository's commit log: each commit, its parents and its changes."""

from __future__ import annotations

import os
from collections.abc import Iterator
from itertools import groupby
from pathlib import Path

from oo_ratchet.core.domain.commitgraph import Change, Commit

from .gitrepo import git_output

_TIMEOUT = 60
# Everything a user's configuration could change in what is read is set here:
# rename detection without git's limit, and one header line for each commit.
_LOG = (
    "log",
    "--topo-order",
    "--root",
    "--parents",
    "--no-abbrev-commit",
    "--no-decorate",
    "--no-color",
    "--no-show-signature",
    "--encoding=UTF-8",
    "--pretty=short",
    "--diff-merges=separate",
    "--no-relative",
    "--name-status",
    "-M",
    "-l0",
    "-z",
    "HEAD",
    "--",
)
_HEADER = "commit "


def read_log(root: Path) -> list[Commit]:
    """Return the commits of HEAD in the repository at ``root``, children first.

    Raises:
        GitError: ``git log`` does not run, or it fails.
    """
    return list(_commits(git_output(root, list(_LOG), _TIMEOUT)))


def _commits(log: bytes) -> Iterator[Commit]:
    """Yield each commit of the ``-z`` ``log``, its merge diffs gathered."""
    for sha, records in groupby(_records(log), key=lambda record: record[0][0]):
        diffs = list(records)
        _, *parents = diffs[0][0]
        changes = {against: tuple(found) for (_, *_), against, found in diffs}
        yield Commit(sha, tuple(parents), changes)


def _records(log: bytes) -> Iterator[tuple[list[str], str, list[Change]]]:
    """Yield each diff of ``log``: commit and parents, against whom, changes.

    A header is ``commit SHA PARENT...``, and for a merge ``(from PARENT)``
    after them: one record for each parent the merge differs from.
    """
    tokens = iter(os.fsdecode(log).split("\0"))
    record: tuple[list[str], str, list[Change]] | None = None
    for token in tokens:
        status = token
        if token.startswith(_HEADER):
            if record is not None:
                yield record
            ids, _, origin = token.partition("\n")[0][len(_HEADER) :].partition(
                " (from "
            )
            words = ids.split()
            against = origin.rstrip(")") or "".join(words[1:2])
            record = (words, against, [])
            # The first status shares a token with the header and the subject.
            status = token.rpartition("\n")[2]
        if status and record is not None:
            old = next(tokens)
            new = next(tokens) if status[0] in "RC" else old
            record[2].append(Change(status[0], old, new))
    if record is not None:
        yield record
