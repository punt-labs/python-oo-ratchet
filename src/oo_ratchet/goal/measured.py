"""Where every declared target of one package stands right now."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.core.application.goalcheck import GoalCheck
from oo_ratchet.core.domain.standings import Standings

from .failures import GoalInputError
from .gateinput import GaugeSet

if TYPE_CHECKING:
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.source_set import SourceSelection


def standings_of(spec: GoalSpec, selection: SourceSelection) -> Standings:
    """Measure each declared target of ``selection``."""
    checks = [GoalCheck(t, g) for t, g in GaugeSet(spec, selection).gauges()]
    return Standings(tuple(c.standing() for c in checks))


def require_directories(selection: SourceSelection) -> None:
    """Refuse a source that is not a directory: a file would be scanned alone."""
    for root in selection.roots:
        if not root.is_dir():
            msg = f"Not a package directory: {root}"
            raise GoalInputError(msg)
