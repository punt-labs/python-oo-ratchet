"""Library-loan design evaluation fixture."""

from __future__ import annotations


class FeePolicy:
    def __init__(self, rate: int) -> None:
        self._rate = rate

    def fee(self, days: int) -> int:
        return (self._weekdays(days) + self._weekends(days)) * self._rate

    def _weekdays(self, days: int) -> int:
        return days - self._weekends(days)

    @staticmethod
    def _weekends(days: int) -> int:
        return days // 7 * 2
