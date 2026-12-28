"""Library-loan design evaluation fixture."""

# pyright: reportPrivateUsage=false
# The private access is the smell this fixture seeds.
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
        return ledger.bill(self) if ledger._rate else 0

    def late(self) -> bool:
        return self._days > 0
