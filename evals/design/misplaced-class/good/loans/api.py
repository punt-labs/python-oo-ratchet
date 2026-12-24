"""Library-loan design evaluation fixture."""

from __future__ import annotations


class _Rate:
    _cents: int

    def __init__(self, cents: int) -> None:
        self._cents = cents

    def of(self, days: int) -> int:
        return days * self._cents

    def is_free(self) -> bool:
        return self._cents == 0


_RATE = _Rate(2)


def quote(days: int) -> int:
    """Quote the late fee in cents."""
    if days < 0:
        raise ValueError("days must be nonnegative")
    return 0 if _RATE.is_free() else _RATE.of(days)
