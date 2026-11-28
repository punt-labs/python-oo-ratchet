"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .adapters.store import FeeStore
from .domain.policy import Policy
from .service.quote import Quoter


def quote(days: int) -> int:
    return Quoter().total(FeeStore().charge(Policy().fee(days)))
