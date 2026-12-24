"""Library-loan design evaluation fixture."""

from __future__ import annotations


class FeePolicy:
    _rate: int
    _grace: int

    def __init__(self, rate: int, grace: int) -> None:
        self._rate = rate
        self._grace = grace

    def fee(self, days: int) -> int:
        return max(0, days - self._grace) * self._rate

    def waived(self, days: int) -> bool:
        return days <= self._grace
