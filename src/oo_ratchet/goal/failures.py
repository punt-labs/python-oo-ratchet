"""What the goal command reports as "no answer" (exit 2) rather than a traceback."""

from __future__ import annotations

from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.layers.failures import FAILURES
from oo_ratchet.suppression.pyproject import PyprojectError

from .gateinput import UnscannableSourceError

UNANSWERABLE: tuple[type[Exception], ...] = (
    *FAILURES,
    GoalConfigError,
    UnscannableSourceError,
    PyprojectError,
    ValueError,
)


class GoalInputError(Exception):
    """The question could not be answered: bad config, bad source, bad tree."""
