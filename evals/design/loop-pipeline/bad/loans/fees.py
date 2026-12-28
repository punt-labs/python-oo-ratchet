"""Library-loan design evaluation fixture."""

from __future__ import annotations


def fee(days: int) -> int:
    """Return the fee for a loan of ``days``."""
    total = 0
    for _day in range(days):
        total += 2
    return total
