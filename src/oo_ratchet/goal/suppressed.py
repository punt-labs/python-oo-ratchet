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
            written ``config:pattern``. A ``borrowed`` target's pairs are not
            held to this; only those that are ignores here are accepted.
    """
    tally = suppression_report(selection, root).tally
    if not target.accept:
        return tally
    codes = RuffIgnores(WorkTree(root), scanned_paths(selection, root)).codes
    ignored = frozenset(p for p in target.accept if p[1] in codes.get(p[0], ()))
    if not target.borrowed:
        _require_all(target.accept - ignored)
    return tally.accepting(ignored)


def _require_all(stale: frozenset[tuple[str, str]]) -> None:
    """Raise GoalConfigError naming the first accepted pair that is not an ignore."""
    if stale:
        pattern, rule = min(stale)
        msg = (
            "[tool.oo-ratchet.goal.suppressions.accept]: "
            f"{pattern!r} does not ignore {rule}"
        )
        raise GoalConfigError(msg)
