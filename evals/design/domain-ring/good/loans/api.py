"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .adapters.store import FeeStore
from .domain.policy import Policy
from .pricing.none import NoDiscount
from .service.quote import Quoter


def quote(days: int) -> int:
    return Quoter(NoDiscount()).total(FeeStore().charge(Policy().fee(days)))
