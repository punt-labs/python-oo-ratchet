"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .terms import LoanTerms


class Pricer:
    def __init__(self) -> None:
        self._minimum = 0

    def fee(self, terms: LoanTerms) -> int:
        return max(self._minimum, terms.days - terms.grace) * terms.rate
