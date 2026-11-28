"""Library-loan design evaluation fixture."""

from __future__ import annotations

from loans.rates.tariff import Tariff


class Policy:
    def __init__(self) -> None:
        self._tariff = Tariff()

    def fee(self, days: int) -> int:
        if days < 0:
            raise ValueError("days must be nonnegative")
        return days * self._tariff.rate()
