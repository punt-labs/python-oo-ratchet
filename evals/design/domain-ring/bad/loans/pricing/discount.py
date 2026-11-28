"""Library-loan design evaluation fixture."""

from __future__ import annotations


class Discount:
    def __init__(self) -> None:
        self._percent = 0

    def apply(self, units: int) -> int:
        return units - units * self._percent // 100
