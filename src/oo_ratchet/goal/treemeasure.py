"""Measure the declared goal in a checkout of another commit of the same repository."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.checkoutselection import CheckoutSelection
from oo_ratchet.core.adapters.stablepaths import StablePaths
from oo_ratchet.core.domain.standings import Standings

from .gateinput import GaugeSet

if TYPE_CHECKING:
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.source_set import SourceSelection


class TreeMeasure:
    """Re-aim a source selection at a scratch checkout and measure every target."""

    _spec: GoalSpec
    _selection: SourceSelection
    _repo: Path

    def __new__(cls, spec: GoalSpec, selection: SourceSelection, repo: Path) -> Self:
        """Bind the goal declaration, the selection and the repository checked out."""
        self = super().__new__(cls)
        self._spec = spec
        self._selection = selection
        self._repo = repo
        return self

    def standings_at(self, sha: str, checkout: Path) -> Standings:
        """Return where the targets stand in ``checkout``, a tree of ``sha``.

        Gap identities are free of the scratch checkout's path.

        Raises ``CheckoutError`` when a source directory is absent at that
        commit, a path leaves the checkout, or the commit has no pyproject.
        """
        selection = CheckoutSelection(self._selection, self._repo).at(sha, checkout)
        gauges = GaugeSet(self._spec, selection).gauges()
        stable = ((t, StablePaths.of(g, checkout)) for t, g in gauges)
        return Standings(tuple(gauge.measure(target) for target, gauge in stable))
