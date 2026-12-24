"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .rates import rate_of


def quote(days: int) -> int:
    """Quote the late fee in cents."""
    if days < 0:
        raise ValueError("days must be nonnegative")
    return days * rate_of("novel")
