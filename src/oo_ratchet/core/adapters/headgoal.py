"""Read the declared goal from the project config inside a checkout of HEAD."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from .checkoutselection import CheckoutSelection
from .goalsettings import GoalSettings

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.summaryports import ScratchTree
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.source_set import SourceSelection


class HeadGoal:
    """The goal as committed at HEAD, found the way ``goal show`` finds it.

    The project config is the nearest pyproject of the selection, resolved
    through links, inside a scratch checkout of HEAD. The work tree is never
    consulted, so the allowance and the layer rules come from one project.
    """

    _tree: ScratchTree
    _selection: SourceSelection
    _repo: Path

    def __new__(cls, tree: ScratchTree, selection: SourceSelection, repo: Path) -> Self:
        """Bind what ``spec`` reads the goal from at HEAD.

        ``tree`` opens HEAD, ``selection`` picks the sources in it, and ``repo``
        is the repository the selection is checked out from.
        """
        self = super().__new__(cls)
        self._tree = tree
        self._selection = selection
        self._repo = repo
        return self

    def spec(self) -> GoalSpec:
        """Return the validated goal; raises when HEAD declares none."""
        with self._tree.open("HEAD") as scratch:
            aimed = CheckoutSelection(self._selection, self._repo).at(
                "HEAD", scratch.root
            )
            return GoalSettings(aimed.layer_settings(parse=False).path).spec()
