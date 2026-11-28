"""Library-loan design evaluation fixture."""

from __future__ import annotations

from loans.storage.source import FlatSource


class FeeStore:
    def __init__(self) -> None:
        self._source = FlatSource()

    def charge(self, units: int) -> int:
        return units * self._source.rate()
