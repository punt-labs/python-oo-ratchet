"""What the merge base recorded, and which rows and files that binds."""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
from functools import cached_property
from itertools import product

from oo_ratchet.core.domain.scores import Rows

from .ports import History


@dataclass(frozen=True)
class BaseRecord:
    """What the merge base and the other binding commits record, read on demand.

    ``base`` is the merge base, ``None`` when none resolves; a row lacking a
    metric is completed from its tree. A baseline is read when first needed, and
    once, so an unreadable one stops only a run that needs it.
    """

    history: History
    renames: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    base: str | None = None
    compares_base: bool = False

    @cached_property
    def recorded(self) -> Rows | None:
        """Return the whole base baseline, whether or not the gate compares it."""
        return None if self.base is None else self.history.baseline_at(self.base)

    @property
    def base_rows(self) -> Rows | None:
        """Return the base rows the gate compares with, as Check does.

        A later commit may so give back part of an earlier commit's gain while
        no worse than the base.
        """
        return self.recorded if self.compares_base else None

    def comparison_rows(self, stored: Rows, path: str) -> list[dict[str, float]]:
        """Return the merge-base row, then the in-tree row; a rename uses its source.

        A file of the base tree whose in-tree row was dropped since (it was
        deleted and added again) is compared with its base row.
        """
        old = self.renames.get(path, path)
        kept = _row(stored, path, old)
        if kept is None and self.base and self._in_tree((self.base,), {path, old}):
            kept = _row(self.recorded, path, old)
        found = (_row(self.base_rows, path, old), kept)
        return [row for row in found if row is not None]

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
        return _bound_paths(self.history, self._commits, self.recorded)

    def _in_tree(self, commits: tuple[str, ...], names: set[str]) -> bool:
        """Return whether a tree of ``commits`` has one of ``names``."""
        pairs = product(commits, names)
        return any(self.history.exists_at(commit, name) for commit, name in pairs)


def _row(rows: Rows | None, path: str, old: str) -> dict[str, float] | None:
    """Return the row under ``path``, else under its rename source ``old``."""
    found = rows or {}
    return found.get(path) or found.get(old)


def _bound_paths(
    history: History, commits: tuple[str, ...], recorded: Rows | None
) -> frozenset[str] | None:
    """Return the paths that have a row in a binding baseline.

    ``None`` with no commit, or when a binding baseline is absent or ``{}``:
    then nothing counts as added.
    """
    if not commits:
        return None
    baselines = _binding_baselines(history, commits, recorded)
    if not all(baselines):
        return None
    return _normalized_keys(baselines)


def _binding_baselines(
    history: History, commits: tuple[str, ...], recorded: Rows | None
) -> list[Rows]:
    """Return the baselines of ``commits`` and HEAD, ``{}`` for an absent one.

    The first commit is the base, whose baseline is ``recorded``. An unborn HEAD
    has no committed baseline.
    """
    later = [history.baseline_at(commit) for commit in commits[1:]]
    at_head = None if history.head() is None else history.baseline_at("HEAD")
    return [rows or {} for rows in (recorded, *later, at_head)]


def _normalized_keys(baselines: list[Rows]) -> frozenset[str]:
    """Return every row key, each as a normalized repository-relative path."""
    return frozenset(posixpath.normpath(path) for rows in baselines for path in rows)
