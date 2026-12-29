"""The suppression tally a goal measures: the scan less the ignores it accepts."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.core.adapters.snapshot import WorkTree
from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.suppression.gateinput import scanned_paths, suppression_report
from oo_ratchet.suppression.listing import RuffIgnores

if TYPE_CHECKING:
    from oo_ratchet.core.domain.goalspec import Target
    from oo_ratchet.core.domain.tallies import Tally
    from oo_ratchet.source_set import SourceSelection


def tally_of(selection: SourceSelection, target: Target, root: Path) -> Tally:
    """Return the suppression tally of ``selection`` without the accepted ignores.

    Raises:
        GoalConfigError: an accepted ``(pattern, rule)`` pair is not an ignore
            of a ruff config; outside the root ``pyproject.toml`` the pattern is
            written ``config:pattern``.
    """
    tally = suppression_report(selection, root).tally
    if not target.accept:
        return tally
    codes = RuffIgnores(WorkTree(root), scanned_paths(selection, root)).codes
    _require_ignored(target.accept, codes)
    return tally.accepting(target.accept)


def _require_ignored(
    accept: frozenset[tuple[str, str]], codes: dict[str, tuple[str, ...]]
) -> None:
    """Raise GoalConfigError for an accepted pair that is not an ignore."""
    for pattern, rule in sorted(accept):
        if rule not in codes.get(pattern, ()):
            msg = (
                "[tool.oo-ratchet.goal.suppressions.accept]: "
                f"{pattern!r} does not ignore {rule}"
            )
            raise GoalConfigError(msg)
