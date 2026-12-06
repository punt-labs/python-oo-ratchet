"""Measure the goal at a starting commit and after each later one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.rounds import Round, Summary

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from oo_ratchet.core.domain.rounds import Commit
    from oo_ratchet.core.domain.standings import Standings

    from .summaryports import ScratchTree


class GoalSummary:
    """Check each commit out in a scratch tree and measure the declared targets.

    The work tree is never touched: every commit, the last included, is
    measured in its own throwaway checkout, which is removed afterwards.
    """

    _tree: ScratchTree
    _measure: Callable[[str, Path], Standings]

    def __new__(
        cls, tree: ScratchTree, measure: Callable[[str, Path], Standings]
    ) -> Self:
        """Build a summarizer that checks out with ``tree`` and scores with ``measure``.

        ``measure`` takes a commit sha and the checkout's root.
        """
        self = super().__new__(cls)
        self._tree = tree
        self._measure = measure
        return self

    def run(self, commits: Sequence[Commit]) -> Summary:
        """Return the summary of ``commits``, the starting one first.

        Raises whatever the tree or the measure raises; no partial summary.
        """
        rounds: list[Round] = []
        for commit in commits:
            with self._tree.open(commit.sha) as scratch:
                rounds.append(Round(commit, self._measure(commit.sha, scratch.root)))
        return Summary(rounds[0], tuple(rounds[1:]))
