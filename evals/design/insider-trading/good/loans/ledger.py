"""Library-loan design evaluation fixture."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .loan import Loan


class Ledger:
    _rate: int

    def __init__(self, value: int) -> None:
        self._rate = value

    def bill(self, loan: Loan) -> int:
        """Charge each day of ``loan`` at this rate."""
        return loan.days() * self._rate if loan.late() else self.waived()

    def waived(self) -> int:
        return 0 * self._rate
