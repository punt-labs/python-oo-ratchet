"""Measure the declared goal in a checkout of another commit of the same repository."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.stablepaths import RepoPaths, ScratchStandings
from oo_ratchet.source_set import SourceSelection

from .gateinput import GaugeSet, UnscannableSourceError

if TYPE_CHECKING:
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.core.domain.standings import Standings


class TreeMeasure:
    """Re-aim a source selection at a scratch checkout and measure every target.

    The selection names paths in the work tree; each has the same path,
    relative to the repository root, inside a checkout of any commit.
    """

    _spec: GoalSpec
    _selection: SourceSelection
    _repo: Path

    def __new__(cls, spec: GoalSpec, selection: SourceSelection, repo: Path) -> Self:
        self = super().__new__(cls)
        self._spec = spec
        self._selection = selection
        self._repo = repo.resolve()
        return self

    def standings_at(self, sha: str, checkout: Path) -> Standings:
        """Return where the targets stand in ``checkout``, a tree of ``sha``.

        Raises ``UnscannableSourceError`` when a source directory is absent at
        that commit.
        """
        selection = self._selection_in(sha, checkout)
        gauges = GaugeSet(self._spec, selection).gauges()
        return ScratchStandings(gauges, checkout).standings()

    def _selection_in(self, sha: str, checkout: Path) -> SourceSelection:
        for root in self._selection.roots:
            if not self._there(root, checkout).is_dir():
                msg = f"{root} is not a directory at {sha}"
                raise UnscannableSourceError(msg)
        selection = self._aimed(checkout)
        found = selection.layer_settings(parse=False).path
        if found is None or not found.resolve().is_relative_to(checkout.resolve()):
            msg = (
                f"no pyproject.toml at {sha}, so no [tool.oo-ratchet.layers] "
                "table to read"
            )
            raise UnscannableSourceError(msg)
        return selection

    def _aimed(self, checkout: Path) -> SourceSelection:
        sel = self._selection
        namespace = sel.namespace
        if namespace is None:
            return SourceSelection(self._there(sel.anchor, checkout))
        project = sel.project
        return SourceSelection.from_roots(
            tuple(self._there(r, checkout) for r in sel.roots),
            namespace,
            None if project is None else self._there(project, checkout),
        )

    def _there(self, path: Path, checkout: Path) -> Path:
        return checkout / RepoPaths(self._repo).relative(path)
