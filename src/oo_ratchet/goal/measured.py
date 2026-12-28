"""Where every declared target of one package stands right now."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .failures import GoalInputError
from .gaugeset import GaugeSet

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.core.domain.standings import Standings
    from oo_ratchet.source_set import SourceSelection


def standings_of(spec: GoalSpec, selection: SourceSelection) -> Standings:
    """Measure each declared target of ``selection``."""
    return GaugeSet(spec, selection).standings()


def project_file(selection: SourceSelection) -> Path:
    """Return the pyproject.toml that governs a selection that can be scanned."""
    if not selection.anchor.exists():
        msg = f"Not found: {selection}"
        raise GoalInputError(msg)
    require_directories(selection)
    pyproject = selection.layer_settings(parse=False).path
    if pyproject is None:
        msg = "no pyproject.toml found: declare [tool.oo-ratchet.goal]"
        raise GoalInputError(msg)
    return pyproject


def require_directories(selection: SourceSelection) -> None:
    """Refuse a source that is not a directory: a file would be scanned alone."""
    for root in selection.roots:
        if not root.is_dir():
            msg = f"Not a package directory: {root}"
            raise GoalInputError(msg)
