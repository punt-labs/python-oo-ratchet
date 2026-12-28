"""Loan terms: each function reads its arguments and returns a new value."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Loan:
    days: int

    def charge(self, rate: int) -> int:
        return self.days * rate


def open_loan(terms: dict[str, int]) -> Loan:
    return Loan(terms["days"])
