"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .rate import Rate

_RATE = Rate(2)


def quote(days: int) -> int:
    """Quote the late fee in cents."""
    if days < 0:
        raise ValueError("days must be nonnegative")
    return 0 if _RATE.is_free() else _RATE.of(days)
