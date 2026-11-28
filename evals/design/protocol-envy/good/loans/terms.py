"""Library-loan design evaluation fixture."""

from __future__ import annotations

from typing import Protocol


class LoanTerms(Protocol):
    """What a pricer needs to know about a loan, whatever stores it."""

    days: int
    rate: int
    grace: int
