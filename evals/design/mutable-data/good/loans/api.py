"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .policy import open_loan, price


def quote(days: int) -> int:
    """Quote the late fee in cents."""
    if days < 0:
        raise ValueError("days must be nonnegative")
    terms = {"days": days, "rate": 2}
    loan = open_loan(terms)
    return price(terms, loan.days)
