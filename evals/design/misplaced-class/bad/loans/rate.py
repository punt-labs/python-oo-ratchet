"""Library-loan design evaluation fixture."""

from __future__ import annotations


class Rate:
    _cents: int

    def __init__(self, cents: int) -> None:
        self._cents = cents

    def of(self, days: int) -> int:
        return days * self._cents

    def is_free(self) -> bool:
        return self._cents == 0
