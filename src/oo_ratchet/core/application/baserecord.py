"""What the merge base recorded, and which rows and files that binds."""

from __future__ import annotations

import posixpath
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property
from itertools import product

from oo_ratchet.core.domain.scores import CompletedRow, Rows

from .completion import RowCompletion
from .ports import CommittedState, History


def by_path(rows: Rows) -> Rows:
    """Key each row by its normalized path too; an exact key wins."""
    return {**{posixpath.normpath(k): v for k, v in rows.items()}, **rows}


@dataclass(frozen=True)
class BaseRecord:
    """What the merge base and the other binding commits record, read on demand.

    ``base`` is the merge base, ``None`` when none resolves; a row lacking a
    metric is completed from its tree. A baseline is read when first needed, and
    once, so an unreadable one stops only a run that needs it.
    """

    history: History
    committed: CommittedState
    renames: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    base: str | None = None
    compares_base: bool = False

    @cached_property
    def recorded(self) -> Rows | None:
        """Return the whole base baseline, whether or not the gate compares it."""
        return None if self.base is None else self.committed.baseline_at(self.base)

    @property
    def base_rows(self) -> Rows | None:
        """Return the base rows the gate compares with, as Check does.

        A later commit may so give back part of an earlier commit's gain while
        no worse than the base.
        """
        return self.recorded if self.compares_base else None

    def base_row(
        self, completion: RowCompletion, path: str, current: Mapping[str, float]
    ) -> CompletedRow | None:
        """Return the base's row of ``path``: recorded, else scored at the base.

        A file the base tree has is never new, whatever its baseline lacks: a
        row, every row (``{}``) or the usual spelling of the key. ``None`` for
        any other file without a row, for a base with no baseline, and for a
        file whose content at the base cannot be scored: each is judged as new.

        Raises:
            GitError: git cannot read the base.
        """
        recorded = self.recorded
        row = _row(by_path(recorded or {}), path, self.renames.get(path, path))
        if row is None and recorded is not None and self.in_base(path):
            return completion.unrecorded(path)
        return completion.complete(path, row, current)

    def held_row(
        self,
        completion: RowCompletion,
        stored: Rows,
        path: str,
        current: Mapping[str, float],
    ) -> CompletedRow | None:
        """Return the in-tree row of ``path``, a rename using its source.

        A file of the base tree with no in-tree row, as after a delete and a
        re-add, has the base's row.
        """
        kept = _row(by_path(stored), path, self.renames.get(path, path))
        if kept is None and self.in_base(path):
            return self.base_row(completion, path, current)
        return completion.complete(path, kept, current)

    def comparison_rows(
        self,
        completion: RowCompletion,
        stored: Rows,
        path: str,
        current: Mapping[str, float],
    ) -> list[CompletedRow]:
        """Return the base row, if the gate compares it, then the held row."""
        based = self.base_row(completion, path, current) if self.compares_base else None
        found = (based, self.held_row(completion, stored, path, current))
        return [row for row in found if row is not None]

    def in_base(self, path: str) -> bool:
        """Return whether the base tree has the module ``path``, or its source."""
        if self.base is None:
            return False
        old = self.renames.get(path)
        if old is None:
            return self.history.exists_at(self.base, path)
        # A module renamed from a file that was not one has no scores there.
        return old.endswith(".py")

    def adds(self, path: str) -> bool:
        """Return whether the branch added ``path``, so no recorded row binds it.

        No binding commit has it or its rename source in its tree, and no
        binding baseline has a row for either.
        """
        names = {path, self.renames.get(path, path)}
        bound = self._bound
        return (
            bound is not None
            and names.isdisjoint(bound)
            and not self._in_tree(self._commits, names)
        )

    @cached_property
    def _commits(self) -> tuple[str, ...]:
        """Return the commits whose files the branch did not add."""
        return () if self.base is None else self.history.binding_commits(self.base)

    @cached_property
    def _bound(self) -> frozenset[str] | None:
        """Return the paths the binding baselines record."""
        return _bound_paths(self.history, self.committed, self._commits, self.recorded)

    def _in_tree(self, commits: tuple[str, ...], names: set[str]) -> bool:
        """Return whether a tree of ``commits`` has one of ``names``."""
        pairs = product(commits, names)
        return any(self.history.exists_at(commit, name) for commit, name in pairs)


def _row(rows: Rows | None, path: str, old: str) -> dict[str, float] | None:
    """Return the row under ``path``, else under its rename source ``old``."""
    found = rows or {}
    row = found.get(path)
    return found.get(old) if row is None else row


def _bound_paths(
    history: History,
    committed: CommittedState,
    commits: tuple[str, ...],
    recorded: Rows | None,
) -> frozenset[str] | None:
    """Return the paths that have a row in a binding baseline.

    ``None`` with no commit, or when a binding baseline is absent or ``{}``:
    then nothing counts as added.
    """
    if not commits:
        return None
    baselines = _binding_baselines(history, committed, commits, recorded)
    if not all(baselines):
        return None
    return _normalized_keys(baselines)


def _binding_baselines(
    history: History,
    committed: CommittedState,
    commits: tuple[str, ...],
    recorded: Rows | None,
) -> list[Rows]:
    """Return the baselines of ``commits`` and HEAD, ``{}`` for an absent one.

    The first commit is the base, whose baseline is ``recorded``. An unborn HEAD
    has no committed baseline.
    """
    later = [committed.baseline_at(commit) for commit in commits[1:]]
    at_head = None if history.head() is None else committed.baseline_at("HEAD")
    return [rows or {} for rows in (recorded, *later, at_head)]


def _normalized_keys(baselines: list[Rows]) -> frozenset[str]:
    """Return every row key, each as a normalized repository-relative path."""
    return frozenset(posixpath.normpath(path) for rows in baselines for path in rows)
