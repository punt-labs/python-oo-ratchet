"""The one cause a ``goal propose --cause`` run plans: the fix list's step for it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.core.adapters.goalfixes import FixRequest
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.domain.remedies import Remedies

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalplanner import Step
    from oo_ratchet.core.domain.standings import Standings
    from oo_ratchet.source_set import SourceSelection


def source_arguments(selection: SourceSelection) -> str:
    """Return the arguments that select ``selection`` in a printed command.

    Empty when the settings already select it: the command needs no source.
    """
    if selection.configured:
        return ""
    return FixRequest.arguments(selection.roots, selection.namespace)


def cause_step(
    selection: SourceSelection, standings: Standings, cause_id: str
) -> Step | None:
    """Find the step for one named cause, with advice that names the scanned source.

    ``selection`` is the scanned source and ``standings`` is where the step is
    found. Return the step for ``cause_id``; ``None`` when no gap has that cause.
    """
    source = source_arguments(selection)
    return DefaultPlanner(Remedies(source=source)).step(standings, cause_id)
