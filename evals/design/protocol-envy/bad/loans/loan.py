"""Library-loan design evaluation fixture."""

from __future__ import annotations


class Loan:
    def __init__(self, days: int, rate: int, grace: int) -> None:
        self.days = days
        self.rate = rate
        self.grace = grace

    def extend(self, extra: int) -> Loan:
        return Loan(self.days + extra, self.rate, self.grace)

    def overdue(self) -> int:
        return max(0, self.days - self.grace)
