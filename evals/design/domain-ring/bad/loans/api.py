"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .adapters.store import FeeStore
from .domain.policy import Policy


def quote(days: int) -> int:
    return FeeStore().charge(Policy().fee(days))
