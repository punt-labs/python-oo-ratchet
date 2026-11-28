"""Library-loan design evaluation fixture."""

from __future__ import annotations

from loans.pricing.discount import Discount


class Quoter:
    def __init__(self) -> None:
        self._discount = Discount()

    def total(self, units: int) -> int:
        return self._discount.apply(units)
