"""Library-loan design evaluation fixture."""

from __future__ import annotations


class _Rate:
    _cents: int

    def __init__(self, cents: int) -> None:
        self._cents = cents

    def of(self, days: int) -> int:
        return days * self._cents

    def is_free(self, days: int) -> bool:
        return days * self._cents == 0


def fee(days: int) -> int:
    """Return the fee for a loan of ``days``."""
    rate = _Rate(2)
    return 0 if rate.is_free(days) else rate.of(days)
