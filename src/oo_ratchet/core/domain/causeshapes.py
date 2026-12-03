"""Whether a string is the id of some check's cause."""

from __future__ import annotations

import re

from .findings import Rules
from .goalspec import GoalConfigError


class UnknownCauseError(GoalConfigError):
    """A cause id that is malformed or names a check that is not declared."""


#: The body of a well-formed id, per check; the check name comes first.
#: Every part is escaped (``CauseEscape.escape``), so a colon is always a
#: separator.
SHAPES: dict[str, re.Pattern[str]] = {
    "layers": re.compile(r"edge:[^:]+:[^:]+|io:[^:]+|unassigned:[^:]+|layer:[^:]+"),
    "design": re.compile(r"[a-z-]+:[^:]+"),
    "design-advisory": re.compile(r"[a-z-]+:[^:]+"),
    "oo": re.compile(r"[^:]+"),
    "coupling": re.compile(r"[^:]+"),
    "suppressions": re.compile(r"[^:]+"),
}
RULES: frozenset[str] = frozenset(str(r) for r in Rules)
RAW_PERCENT: re.Pattern[str] = re.compile(r"%(?!25|3A)")
CLUMP: re.Pattern[str] = re.compile(r"[0-9a-f]{8}")


def check_of(cause_id: str) -> str:
    """Return the check ``cause_id`` names, or raise if it is malformed."""
    check, _, body = cause_id.partition(":")
    shape = SHAPES.get(check)
    if shape is None or not shape.fullmatch(body) or not _canonical(check, body):
        msg = f"unknown cause id {cause_id!r}: not the id of any check's cause"
        raise UnknownCauseError(msg)
    return check


def _canonical(check: str, body: str) -> bool:
    """Return whether ``body`` is in the escaped form ``CauseIds`` prints.

    A ``%`` that is not part of ``%25`` or ``%3A`` is raw text ``escape``
    would have encoded, so the id could never have been printed.
    """
    return RAW_PERCENT.search(body) is None and _known(check, body)


def _known(check: str, body: str) -> bool:
    """Return whether a design id names a rule a design scan can report."""
    if check not in ("design", "design-advisory"):
        return True
    rule, _, rest = body.partition(":")
    if rule == "data-clump":
        return CLUMP.fullmatch(rest) is not None
    return rule in RULES
