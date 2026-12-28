"""Library-loan design evaluation fixture."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .ledger import Ledger


class Loan:
    _days: int

    def __init__(self, value: int) -> None:
        self._days = value

    def cost(self, ledger: Ledger) -> int:
        """Return the fee this loan owes under the rate of ``ledger``."""
        return ledger.bill(self) if self.late() else 0

    def days(self) -> int:
        return self._days

    def late(self) -> bool:
        return self._days > 0
