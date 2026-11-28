"""Library-loan design evaluation fixture."""

from __future__ import annotations

from loans.storage.source import RateSource


class FeeStore:
    def __init__(self, source: RateSource) -> None:
        self._source = source

    def charge(self, units: int) -> int:
        return units * self._source.rate()
