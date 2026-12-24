"""Measure the goal at a starting commit and after each later one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.core.domain.rounds import Round, Summary

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from oo_ratchet.core.domain.rounds import Commit
    from oo_ratchet.core.domain.standings import Standings

    from .summaryports import ScratchTree


def goal_summary(
    tree: ScratchTree,
    measure: Callable[[str, Path], Standings],
    commits: Sequence[Commit],
) -> Summary:
    """Check each commit out in a scratch tree and measure the declared targets.

    Return the summary of ``commits``, the starting one first. ``tree`` checks
    out and ``measure`` scores; ``measure`` takes a commit sha and the
    checkout's root. The work tree is never touched: every commit, the last
    included, is measured in its own throwaway checkout, which is removed
    afterwards.

    Raises whatever the tree or the measure raises; no partial summary.
    """
    rounds: list[Round] = []
    for commit in commits:
        with tree.open(commit.sha) as scratch:
            rounds.append(Round(commit, measure(commit.sha, scratch.root)))
    return Summary(rounds[0], tuple(rounds[1:]))
