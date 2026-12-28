"""Loan terms: both functions change what the caller handed them."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Loan:
    days: int


def open_loan(terms: dict[str, int]) -> Loan:
    return Loan(terms.pop("days"))


def price(terms: dict[str, int], days: int) -> int:
    terms["rate"] = 2
    return days * terms["rate"]
