"""Library-loan design evaluation fixture."""

from __future__ import annotations


def fee(days: int) -> int:
    """Return the fee for a loan of ``days``."""
    return sum(2 for _ in range(days))
