"""Library-loan design evaluation fixture."""

from __future__ import annotations


def _weekdays(days: int) -> int:
    return days - _weekends(days)


def _weekends(days: int) -> int:
    return days // 7 * 2


class FeePolicy:
    def __init__(self, rate: int) -> None:
        self._rate = rate

    def fee(self, days: int) -> int:
        return (_weekdays(days) + _weekends(days)) * self._rate


class FeeQuote:
    def __init__(self, policy: FeePolicy, days: int) -> None:
        self._policy = policy
        self._days = days

    def cents(self) -> int:
        return self._policy.fee(self._days)
