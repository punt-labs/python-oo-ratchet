"""Library-loan design evaluation fixture."""

from __future__ import annotations

from .adapters.flat import FlatSource
from .adapters.store import FeeStore
from .domain.policy import Policy


def quote(days: int) -> int:
    return FeeStore(FlatSource()).charge(Policy().fee(days))
