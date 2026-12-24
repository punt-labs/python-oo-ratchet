"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .policy import FeePolicy

_POLICY = FeePolicy(2)


def quote(days: int) -> int:
    """Quote the late fee in cents."""
    if days < 0:
        raise ValueError("days must be nonnegative")
    return _POLICY.fee(days)
