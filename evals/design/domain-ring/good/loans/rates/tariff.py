"""Library-loan design evaluation fixture."""

from __future__ import annotations


class Tariff:
    def __init__(self) -> None:
        self._rate = 1

    def rate(self) -> int:
        return self._rate
