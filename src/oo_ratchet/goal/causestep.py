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


def cause_step(
    selection: SourceSelection, standings: Standings, cause_id: str
) -> Step | None:
    """Return the step for ``cause_id`` in ``standings``, ``None`` when no gap has it.

    Its advice names ``selection``, the source that was scanned.
    """
    source = FixRequest.arguments(selection.roots, selection.namespace)
    return DefaultPlanner(Remedies(source=source)).step(standings, cause_id)
