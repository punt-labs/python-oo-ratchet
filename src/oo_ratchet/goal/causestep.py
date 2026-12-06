"""The one cause a ``goal propose --cause`` run plans: the fix list's step for it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalfixes import FixRequest
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.domain.remedies import Remedies

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalplanner import Step
    from oo_ratchet.core.domain.standings import Standings
    from oo_ratchet.source_set import SourceSelection


class CauseStep:
    """Finds the step for one named cause, with advice that names the scanned source."""

    _selection: SourceSelection
    _standings: Standings

    def __new__(cls, selection: SourceSelection, standings: Standings) -> Self:
        """Bind the scanned source and the standings the step is found in."""
        self = super().__new__(cls)
        self._selection = selection
        self._standings = standings
        return self

    def of(self, cause_id: str) -> Step | None:
        """Return the step for ``cause_id``; ``None`` when no gap has that cause."""
        source = FixRequest.arguments(self._selection.roots, self._selection.namespace)
        return DefaultPlanner(Remedies(source=source)).step(self._standings, cause_id)
