"""What the merge base recorded, and which rows and files that binds."""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
from itertools import product

from oo_ratchet.core.domain.scores import Rows

from .ports import History


@dataclass(frozen=True, slots=True)
class BaseRecord:
    """The baseline committed at the merge base, read with the renames since it.

    ``base`` is that commit, ``None`` when none resolves; a row lacking a metric
    is completed from its tree. ``recorded`` is the whole base baseline, whether
    or not the gate compares with it. ``base_rows`` is the part it does compare
    with, as Check does, so a later commit may give back part of an earlier
    commit's gain while no worse than the base.
    ``commits`` are those whose files the branch did not add, and ``bound`` the
    paths their baselines and HEAD's record.
    """

    history: History
    renames: dict[str, str] = field(default_factory=lambda: dict[str, str]())
    base: str | None = None
    recorded: Rows | None = None
    base_rows: Rows | None = None
    commits: tuple[str, ...] = ()
    bound: frozenset[str] | None = None

    @classmethod
    def read(
        cls,
        history: History,
        base: str | None,
        renames: dict[str, str],
        *,
        compares_base: bool,
    ) -> BaseRecord:
        """Return the record at ``base``; only ``compares_base`` sets base rows."""
        recorded = None if base is None else history.baseline_at(base)
        base_rows = recorded if compares_base else None
        commits = () if base is None else history.binding_commits(base)
        bound = _bound_paths(history, commits, recorded)
        return cls(history, renames, base, recorded, base_rows, commits, bound)

    def comparison_rows(self, stored: Rows, path: str) -> list[dict[str, float]]:
        """Return the merge-base row, then the in-tree row; a rename uses its source.

        An in-tree row dropped since the base (its file was deleted) leaves the
        base row to compare with.
        """
        old = self.renames.get(path, path)
        kept = _row(stored, path, old)
        if kept is None:
            kept = _row(self.recorded, path, old)
        found = (_row(self.base_rows, path, old), kept)
        return [row for row in found if row is not None]

    def adds(self, path: str) -> bool:
        """Return whether the branch added ``path``, so no recorded row binds it.

        No binding commit has it or its rename source in its tree, and no
        binding baseline has a row for either.
        """
        names = {path, self.renames.get(path, path)}
        return (
            self.bound is not None
            and names.isdisjoint(self.bound)
            and not any(
                self.history.exists_at(commit, name)
                for commit, name in product(self.commits, names)
            )
        )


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

    The first commit is the base, whose baseline is ``recorded``.
    """
    later = (history.baseline_at(commit) for commit in (*commits[1:], "HEAD"))
    return [rows or {} for rows in (recorded, *later)]


def _normalized_keys(baselines: list[Rows]) -> frozenset[str]:
    """Return every row key, each as a normalized repository-relative path."""
    return frozenset(posixpath.normpath(path) for rows in baselines for path in rows)
