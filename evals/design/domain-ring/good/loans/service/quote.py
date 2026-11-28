"""Library-loan design evaluation fixture."""

from __future__ import annotations

from loans.pricing.discount import Discounting


class Quoter:
    def __init__(self, discount: Discounting) -> None:
        self._discount = discount

    def total(self, units: int) -> int:
        return self._discount.apply(units)
