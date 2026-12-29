"""Measure the declared goal in a checkout of another commit of the same repository."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.checkoutselection import CheckoutSelection
from oo_ratchet.core.adapters.headgoal import commit_goal
from oo_ratchet.core.domain.commitgoal import CommitGoal
from oo_ratchet.core.domain.rounds import Movement, Round

from .failures import UNANSWERABLE, GoalInputError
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

    def round_at(self, commit: Commit, checkout: Path, before: Round | None) -> Round:
        """Return where the targets stand in ``checkout``, a tree of ``commit``.

        The goal tables are the commit's own. Where they count differently from
        those of ``before``, the tree is also counted as ``before`` counts.
        Raises ``GoalInputError``, naming the commit, when its tree or its
        config cannot be measured.
        """
        try:
            return self._measure(commit, checkout, before)
        except UNANSWERABLE as exc:
            said = str(exc)
            msg = said if commit.sha in said else f"at {commit.sha}: {said}"
            raise GoalInputError(msg) from exc

    def _measure(self, commit: Commit, checkout: Path, before: Round | None) -> Round:
        aimed = CheckoutSelection(self._selection, self._repo)
        selection = aimed.at(commit.sha, checkout)
        goal = CommitGoal.of(self._spec, commit_goal(selection))
        standings = GaugeSet(goal.spec, selection).standings_in(checkout)
        made = Round(commit, standings, goal.undeclared, goal.spec)
        if before is None or before.goal is None:
            return made
        if not Movement(before, made).recounted:
            return made
        lent = CommitGoal.of(before.goal, None).spec
        same = GaugeSet(lent, selection).standings_in(checkout)
        return replace(made, as_before=same)
