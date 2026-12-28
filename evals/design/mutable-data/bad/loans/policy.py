"""Loan terms: both functions change what the caller handed them."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Loan:
    days: int
    fee: int = 0


def open_loan(terms: dict[str, int]) -> Loan:
    return Loan(terms.pop("days"))


def charge(loan: Loan, terms: dict[str, int]) -> None:
    loan.fee = loan.days * terms["rate"]
