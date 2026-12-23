"""Library-loan design evaluation fixture."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _Terms:
    rate: int
    grace: int


class FeePolicy:
    _terms: _Terms

    def __init__(self, rate: int, grace: int) -> None:
        self._terms = _Terms(rate, grace)

    def fee(self, days: int) -> int:
        return max(0, days - self._terms.grace) * self._terms.rate

    def waived(self, days: int) -> bool:
        return days <= self._terms.grace
