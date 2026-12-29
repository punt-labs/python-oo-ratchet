"""Measure the declared goal in a checkout of another commit of the same repository."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.checkoutselection import CheckoutSelection
from oo_ratchet.core.adapters.headgoal import commit_goal
from oo_ratchet.core.domain.commitgoal import CommitGoal
from oo_ratchet.core.domain.rounds import Round

from .gaugeset import GaugeSet

if TYPE_CHECKING:
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.core.domain.rounds import Commit
    from oo_ratchet.source_set import SourceSelection


class TreeMeasure:
    """Re-aim a source selection at a scratch checkout and measure every target."""

    _spec: GoalSpec
    _selection: SourceSelection
    _repo: Path

    def __new__(cls, spec: GoalSpec, selection: SourceSelection, repo: Path) -> Self:
        """Bind the goal at ``HEAD``, the selection and the repository checked out."""
        self = super().__new__(cls)
        self._spec = spec
        self._selection = selection
        self._repo = repo
        return self

    def round_at(self, commit: Commit, checkout: Path) -> Round:
        """Return where the targets stand in ``checkout``, a tree of ``commit``.

        The goal tables are the commit's own. Raises ``CheckoutError`` when a
        source directory is absent at that commit, a path leaves the checkout,
        or the commit has no pyproject, and ``GoalConfigError`` when its goal
        tables cannot be validated.
        """
        aimed = CheckoutSelection(self._selection, self._repo)
        selection = aimed.at(commit.sha, checkout)
        goal = CommitGoal.of(self._spec, commit_goal(selection, commit.sha))
        standings = GaugeSet(goal.spec, selection).standings_in(checkout)
        return Round(commit, standings, goal.undeclared)
