"""Where every declared target of one package stands right now."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.sources import Sources

from .failures import GoalInputError
from .gaugeset import GaugeSet
from .reviewedpaths import ReviewedPaths

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.adapters.goalconfig import GoalConfig
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.core.domain.reviewed import Reviews
    from oo_ratchet.core.domain.standings import Standings
    from oo_ratchet.source_set import SourceSelection


def standings_of(spec: GoalSpec, selection: SourceSelection) -> Standings:
    """Measure each declared target of ``selection``."""
    return GaugeSet(spec, selection).standings()


def project_file(selection: SourceSelection) -> Path:
    """Return the pyproject.toml that governs a selection that can be scanned."""
    if not Sources.present(selection.anchor):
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
        if not Sources.directory(root):
            msg = f"Not a package directory: {root}"
            raise GoalInputError(msg)


def smell_reviews(selection: SourceSelection, config: GoalConfig) -> Reviews:
    """Return the records a smell review leaves out; their files must exist."""
    reviews = config.reviews()
    fault = ReviewedPaths(selection).fault(reviews)
    if fault is not None:
        msg = f"[tool.oo-ratchet.goal.design-advisory]: {fault}"
        raise GoalInputError(msg)
    return reviews
